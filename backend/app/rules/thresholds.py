"""Pure threshold evaluation and the excursion state machine (no I/O — unit-testable).

States per (device, metric):

    NORMAL ──violation──► PENDING ──violation persists ≥ delay──► EXCURSION
       ▲                     │ back within limits                    │ recovered (with hysteresis)
       └─────────────────────┘                                        ▼
       ▲                                         relapse ◄──── RECOVERING
       └──────── recovered continuously ≥ recovery delay ──────────────┘

Durations are measured on device-recorded timestamps.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from app.models.enums import Direction, Metric, ReadingStatus, RuleStateName


@dataclass(frozen=True)
class Limits:
    low: float | None
    high: float | None
    hysteresis: float

    @property
    def defined(self) -> bool:
        return self.low is not None or self.high is not None


def limits_for(version: Any, metric: Metric) -> Limits | None:
    """Extract limits for a metric from a profile version (duck-typed for testability)."""
    if version is None:
        return None
    if metric == Metric.TEMPERATURE:
        return Limits(version.temp_min_c, version.temp_max_c, version.temp_hysteresis_c or 0.0)
    limits = Limits(version.humidity_min_rh, version.humidity_max_rh, version.humidity_hysteresis_rh or 0.0)
    return limits if limits.defined else None


def classify(value: float, limits: Limits) -> ReadingStatus:
    if limits.high is not None and value > limits.high:
        return ReadingStatus.HIGH
    if limits.low is not None and value < limits.low:
        return ReadingStatus.LOW
    return ReadingStatus.NORMAL


def direction_of(status: ReadingStatus) -> Direction | None:
    return {ReadingStatus.HIGH: Direction.HIGH, ReadingStatus.LOW: Direction.LOW}.get(status)


def limit_value(limits: Limits, direction: Direction) -> float:
    value = limits.high if direction == Direction.HIGH else limits.low
    assert value is not None
    return value


def is_recovered(value: float, limits: Limits, direction: Direction) -> bool:
    """Inside limits by at least the hysteresis band on the side that was violated."""
    if classify(value, limits) != ReadingStatus.NORMAL:
        return False
    if direction == Direction.HIGH:
        return limits.high is None or value <= limits.high - limits.hysteresis
    return limits.low is None or value >= limits.low + limits.hysteresis


@dataclass(frozen=True)
class RuleState:
    state: RuleStateName = RuleStateName.NORMAL
    direction: Direction | None = None
    violation_started_at: datetime | None = None
    recovery_started_at: datetime | None = None
    last_evaluated_at: datetime | None = None


@dataclass(frozen=True)
class RuleEvent:
    kind: str  # "excursion_started" | "excursion_ended"
    direction: Direction
    at: datetime  # started_at for start events, ended_at (back in range) for end events


@dataclass
class StepResult:
    state: RuleState
    events: list[RuleEvent] = field(default_factory=list)


def step(
    current: RuleState,
    value: float,
    at: datetime,
    limits: Limits,
    *,
    excursion_delay_seconds: int,
    recovery_delay_seconds: int,
    allow_new_excursion: bool = True,
    gap_reset_seconds: float | None = None,
) -> StepResult:
    """Advance the state machine with one in-order reading."""
    status = classify(value, limits)
    violating_dir = direction_of(status)
    events: list[RuleEvent] = []
    state = current

    # A long data gap invalidates an unconfirmed (pending) violation: we cannot claim continuity.
    if (
        state.state == RuleStateName.PENDING
        and gap_reset_seconds is not None
        and state.last_evaluated_at is not None
        and (at - state.last_evaluated_at).total_seconds() > gap_reset_seconds
    ):
        state = RuleState(last_evaluated_at=state.last_evaluated_at)

    def start_pending(direction: Direction) -> RuleState:
        pending = RuleState(RuleStateName.PENDING, direction, at, None, at)
        if excursion_delay_seconds <= 0 and allow_new_excursion:
            events.append(RuleEvent("excursion_started", direction, at))
            return replace(pending, state=RuleStateName.EXCURSION)
        return pending

    if state.state == RuleStateName.NORMAL:
        new = start_pending(violating_dir) if violating_dir else RuleState(last_evaluated_at=at)

    elif state.state == RuleStateName.PENDING:
        assert state.direction is not None and state.violation_started_at is not None
        if violating_dir is None:
            new = RuleState(last_evaluated_at=at)
        elif violating_dir != state.direction:
            new = start_pending(violating_dir)
        elif (at - state.violation_started_at).total_seconds() >= excursion_delay_seconds and allow_new_excursion:
            events.append(RuleEvent("excursion_started", state.direction, state.violation_started_at))
            new = replace(state, state=RuleStateName.EXCURSION, last_evaluated_at=at)
        else:
            new = replace(state, last_evaluated_at=at)

    elif state.state == RuleStateName.EXCURSION:
        assert state.direction is not None
        if violating_dir is not None and violating_dir != state.direction:
            # Swung straight past the band to the opposite limit: close this excursion, start anew.
            events.append(RuleEvent("excursion_ended", state.direction, at))
            new = start_pending(violating_dir)
        elif is_recovered(value, limits, state.direction):
            if recovery_delay_seconds <= 0:
                events.append(RuleEvent("excursion_ended", state.direction, at))
                new = RuleState(last_evaluated_at=at)
            else:
                new = replace(state, state=RuleStateName.RECOVERING, recovery_started_at=at, last_evaluated_at=at)
        else:
            new = replace(state, last_evaluated_at=at)

    else:  # RECOVERING
        assert state.direction is not None and state.recovery_started_at is not None
        if violating_dir is not None and violating_dir != state.direction:
            events.append(RuleEvent("excursion_ended", state.direction, state.recovery_started_at))
            new = start_pending(violating_dir)
        elif not is_recovered(value, limits, state.direction):
            new = replace(state, state=RuleStateName.EXCURSION, recovery_started_at=None, last_evaluated_at=at)
        elif (at - state.recovery_started_at).total_seconds() >= recovery_delay_seconds:
            events.append(RuleEvent("excursion_ended", state.direction, state.recovery_started_at))
            new = RuleState(last_evaluated_at=at)
        else:
            new = replace(state, last_evaluated_at=at)

    return StepResult(new, events)
