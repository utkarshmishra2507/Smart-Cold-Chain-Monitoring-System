"""Unit tests for the pure excursion state machine."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models.enums import Direction, ReadingStatus, RuleStateName
from app.rules.thresholds import Limits, RuleState, classify, is_recovered, step

T0 = datetime(2026, 12, 5, 5, 0, tzinfo=timezone.utc)
LIM = Limits(low=2.0, high=8.0, hysteresis=0.3)


def run(values, delay=300, recovery=120, interval=60, start=None, allow=True, gap_reset=None):
    state = start or RuleState()
    events = []
    states = []
    for i, v in enumerate(values):
        result = step(state, v, T0 + timedelta(seconds=i * interval), LIM, excursion_delay_seconds=delay,
                      recovery_delay_seconds=recovery, allow_new_excursion=allow, gap_reset_seconds=gap_reset)
        state = result.state
        events += result.events
        states.append(state.state)
    return state, events, states


def test_classify_and_hysteresis():
    assert classify(8.0, LIM) == ReadingStatus.NORMAL  # limits are inclusive
    assert classify(8.01, LIM) == ReadingStatus.HIGH and classify(1.99, LIM) == ReadingStatus.LOW
    assert not is_recovered(7.9, LIM, Direction.HIGH)  # inside the hysteresis band
    assert is_recovered(7.7, LIM, Direction.HIGH)
    assert is_recovered(2.3, LIM, Direction.LOW) and not is_recovered(2.2, LIM, Direction.LOW)


def test_normal_readings_never_trigger():
    state, events, _ = run([5.0, 6.0, 7.9, 8.0, 2.0, 4.0])
    assert state.state == RuleStateName.NORMAL and events == []


def test_short_spike_does_not_create_excursion():
    _, events, states = run([5, 12, 5, 5])
    assert events == [] and states[1] == RuleStateName.PENDING and states[-1] == RuleStateName.NORMAL


def test_persistent_high_creates_one_excursion_with_original_start_time():
    state, events, states = run([5, 9, 9.5, 10, 10, 10, 10, 10, 10])
    starts = [e for e in events if e.kind == "excursion_started"]
    assert len(starts) == 1
    assert starts[0].direction == Direction.HIGH and starts[0].at == T0 + timedelta(seconds=60)
    assert states.index(RuleStateName.EXCURSION) == 6  # 300 s after the first violation
    assert state.state == RuleStateName.EXCURSION


def test_recovery_requires_hysteresis_and_recovery_delay():
    values = [9] * 7 + [7.9, 7.9] + [7.5, 7.5, 7.5]  # 7.9 is inside hysteresis band
    state, events, states = run(values)
    assert states[7] == RuleStateName.EXCURSION and states[9] == RuleStateName.RECOVERING
    end = [e for e in events if e.kind == "excursion_ended"]
    assert len(end) == 1 and end[0].at == T0 + timedelta(seconds=9 * 60)  # back-in-range time
    assert state.state == RuleStateName.NORMAL


def test_relapse_during_recovery_keeps_same_excursion():
    values = [9] * 7 + [7.0, 9.0, 9.0, 7.0, 7.0, 7.0]
    _, events, _ = run(values)
    assert [e.kind for e in events] == ["excursion_started", "excursion_ended"]


def test_low_excursion_and_direction_change():
    _, events, _ = run([1.0] * 7)
    assert events[0].direction == Direction.LOW
    _, events, _ = run([9] * 7 + [1.0] * 7)
    assert [(e.kind, e.direction) for e in events] == [
        ("excursion_started", Direction.HIGH), ("excursion_ended", Direction.HIGH),
        ("excursion_started", Direction.LOW)]


def test_zero_delay_triggers_immediately():
    _, events, states = run([5, 9], delay=0)
    assert states[1] == RuleStateName.EXCURSION and events[0].at == T0 + timedelta(seconds=60)


def test_maintenance_suppresses_new_excursions_but_tracks_recovery():
    _, events, states = run([9] * 10, allow=False)
    assert events == [] and states[-1] == RuleStateName.PENDING
    active = RuleState(RuleStateName.EXCURSION, Direction.HIGH, T0, None, T0)
    _, events, _ = run([7.0, 7.0, 7.0], start=active, allow=False)
    assert [e.kind for e in events] == ["excursion_ended"]


def test_data_gap_resets_unconfirmed_pending_violation():
    pending = RuleState(RuleStateName.PENDING, Direction.HIGH, T0 - timedelta(hours=2), None,
                        T0 - timedelta(hours=2))
    state, events, _ = run([9], start=pending, gap_reset=600)
    assert events == [] and state.violation_started_at == T0  # restarted, not 2 h old
