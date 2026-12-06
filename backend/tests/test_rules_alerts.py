"""Rules engine end-to-end through the real processor: excursions, alerts, conditions, offline, back-fill."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core.errors import BusinessRuleError
from app.models.alert import Alert, Notification
from app.models.audit import AuditEvent
from app.models.device import DeviceRuleState, DeviceStatus
from app.models.enums import (
    AlertCategory,
    AlertSeverity,
    AlertStatus,
    ConditionStatus,
    Connectivity,
    DetectionMode,
    Metric,
    RuleStateName,
)
from app.models.excursion import Excursion
from app.models.user import User
from app.rules.retrospective import run_retrospective_analysis
from app.rules.status_monitor import run_connectivity_check
from app.services import alerts as alert_service
from app.services.alerts import escalate_overdue
from app.services.audit import Actor
from tests.factories import build_monitored_device, ok, register_device
from tests.helpers import Clock, make_processor, reading, send, stream


def _all(db, model):
    db.expire_all()
    return db.execute(select(model).order_by(model.id)).unique().scalars().all()


def _recipients(db, notifications) -> set[str]:
    ids = {n.user_id for n in notifications}
    return set(db.execute(select(User.username).where(User.id.in_(ids))).scalars())


ADMIN = Actor.system("test")  # stands in for a user actor in direct service calls


def _count(db, model) -> int:
    db.expire_all()
    return db.execute(select(func.count()).select_from(model)).scalar_one()


# --- excursions -----------------------------------------------------------------------------------

def test_persistent_high_temperature_creates_excursion_alert_and_recovers(client, admin_headers, make_user, db):
    make_user("operator")
    make_user("viewer")
    build_monitored_device(client, admin_headers)  # 2–8 °C, delay 300 s, recovery 120 s, hysteresis 0.3
    clock = Clock()
    p = make_processor(clock)
    t0 = clock.now
    seq = stream(p, clock, "TEMP-001", [5.0, 9.0, 9.4, 9.8, 9.6, 9.5])  # violation from t0+60, last at t0+300
    assert _count(db, Excursion) == 0, "persistence delay not yet met"
    seq = stream(p, clock, "TEMP-001", [9.7], start_seq=seq)  # t0+360: 300 s after the violation started
    excursion = _all(db, Excursion)[0]
    assert excursion.started_at == t0 + timedelta(seconds=60)
    assert excursion.detected_at == t0 + timedelta(seconds=360)
    assert excursion.condition_status == ConditionStatus.ACTIVE and excursion.status.value == "open"
    assert excursion.detection_mode == DetectionMode.REAL_TIME and excursion.limit_value == 8.0
    assert excursion.peak_value == 9.8 and excursion.reading_count == 6
    alert = _all(db, Alert)[0]
    assert alert.category == AlertCategory.TEMPERATURE_HIGH and alert.severity == AlertSeverity.CRITICAL
    assert alert.excursion_id == excursion.id and alert.is_active and alert.status == AlertStatus.OPEN
    assert alert.is_simulated and "8 °C" in alert.description
    # in-app notifications for admin + operator, not for the viewer
    assert _recipients(db, _all(db, Notification)) == {"admin", "operator_user"}

    # 7.8 is inside 2–8 but within the 0.3 °C hysteresis band → not yet recovering
    seq = stream(p, clock, "TEMP-001", [7.8], start_seq=seq)
    assert db.get(DeviceRuleState, (excursion.device_id, Metric.TEMPERATURE)).state == RuleStateName.EXCURSION
    recovery_start = clock.now
    stream(p, clock, "TEMP-001", [7.5, 6.0, 5.5], start_seq=seq)  # recovering for 120 s
    db.expire_all()
    excursion = db.get(Excursion, excursion.id)
    assert excursion.condition_status == ConditionStatus.RECOVERED and excursion.ended_at == recovery_start
    alert = db.get(Alert, alert.id)
    assert not alert.is_active and alert.cleared_at == recovery_start
    assert alert.status == AlertStatus.OPEN  # recovery never closes the record: people must review it
    with pytest.raises(BusinessRuleError, match="excursion investigation workflow"):
        alert_service.resolve(db, ADMIN, alert.id, "done")
    actions = {a for (a,) in db.execute(select(AuditEvent.action))}
    assert {"excursion.created", "alert.raised", "excursion.recovered", "alert.cleared"} <= actions


def test_short_spike_below_persistence_delay_does_not_alert(client, admin_headers, db):
    build_monitored_device(client, admin_headers)
    clock = Clock()
    stream(make_processor(clock), clock, "TEMP-001", [5.0, 9.5, 10.1, 9.2, 5.0, 5.1])
    assert _count(db, Excursion) == 0 and _count(db, Alert) == 0


def test_dip_inside_limits_restarts_persistence_timer(client, admin_headers, db):
    build_monitored_device(client, admin_headers)
    clock = Clock()
    stream(make_processor(clock), clock, "TEMP-001", [9.0, 9.0, 9.0, 7.9, 9.0, 9.0, 9.0, 9.0])
    assert _count(db, Excursion) == 0


def test_low_temperature_and_humidity_excursions(client, admin_headers, db):
    build_monitored_device(client, admin_headers, excursion_delay_seconds=120)
    clock = Clock()
    stream(make_processor(clock), clock, "TEMP-001", [1.2, 1.0, 0.8, 1.1], humidity=82.0)
    by_category = {a.category: a for a in _all(db, Alert)}
    assert by_category[AlertCategory.TEMPERATURE_LOW].severity == AlertSeverity.CRITICAL
    assert by_category[AlertCategory.HUMIDITY_HIGH].severity == AlertSeverity.WARNING
    temp = next(e for e in _all(db, Excursion) if e.metric == Metric.TEMPERATURE)
    assert temp.peak_value == 0.8 and temp.limit_value == 2.0


def test_maintenance_mode_suppresses_new_excursions(client, admin_headers, db):
    setup = build_monitored_device(client, admin_headers, excursion_delay_seconds=60)
    ok(client.post(f"/api/v1/devices/{setup['device']['id']}/admin-state", headers=admin_headers,
                   json={"state": "maintenance", "reason": "probe replacement"}))
    clock = Clock()
    stream(make_processor(clock), clock, "TEMP-001", [12.0] * 5, battery_percentage=5)
    assert _count(db, Excursion) == 0 and _count(db, Alert) == 0


def test_excursion_alert_is_not_duplicated_and_new_episode_gets_new_record(client, admin_headers, db):
    build_monitored_device(client, admin_headers, excursion_delay_seconds=60, recovery_delay_seconds=60)
    clock = Clock()
    p = make_processor(clock)
    seq = stream(p, clock, "TEMP-001", [9.0] * 6)
    assert _count(db, Excursion) == 1 and _count(db, Alert) == 1
    seq = stream(p, clock, "TEMP-001", [5.0, 5.0, 5.0], start_seq=seq)
    stream(p, clock, "TEMP-001", [9.0] * 3, start_seq=seq)
    excursions = _all(db, Excursion)
    assert len(excursions) == 2
    assert [e.condition_status for e in excursions] == [ConditionStatus.RECOVERED, ConditionStatus.ACTIVE]
    assert _count(db, Alert) == 2


# --- device conditions ----------------------------------------------------------------------------

def test_low_battery_alert_with_hysteresis(client, admin_headers, db):
    build_monitored_device(client, admin_headers)
    clock = Clock()
    p = make_processor(clock)
    seq = stream(p, clock, "TEMP-001", [5.0], battery_percentage=15)
    alert = _all(db, Alert)[0]
    assert alert.category == AlertCategory.LOW_BATTERY and alert.is_active and alert.measured_value == 15
    seq = stream(p, clock, "TEMP-001", [5.0], start_seq=seq, battery_percentage=22)  # < 20 + 5
    assert _all(db, Alert)[0].is_active
    stream(p, clock, "TEMP-001", [5.0], start_seq=seq, battery_percentage=60)
    alert = _all(db, Alert)[0]
    assert not alert.is_active and alert.status == AlertStatus.OPEN
    resolved = alert_service.resolve(db, ADMIN, alert.id, "Battery replaced")
    assert resolved.status == AlertStatus.RESOLVED


def test_door_open_too_long(client, admin_headers, db):
    build_monitored_device(client, admin_headers)  # door limit 120 s
    clock = Clock()
    p = make_processor(clock)
    seq = stream(p, clock, "TEMP-001", [5.0, 5.0], door_open=True)
    assert _count(db, Alert) == 0
    seq = stream(p, clock, "TEMP-001", [5.0], start_seq=seq, door_open=True)
    alert = _all(db, Alert)[0]
    assert alert.category == AlertCategory.DOOR_OPEN and alert.measured_value == 120
    stream(p, clock, "TEMP-001", [5.0], start_seq=seq, door_open=False)
    assert not _all(db, Alert)[0].is_active


# --- connectivity ----------------------------------------------------------------------------------

def test_offline_detection_uses_heartbeat_timeout_and_clears_on_return(client, admin_headers, db):
    setup = build_monitored_device(client, admin_headers)
    register_device(client, admin_headers, setup["area"]["id"], uid="TEMP-NEVER")  # never connects
    clock = Clock()
    p = make_processor(clock)
    seq = stream(p, clock, "TEMP-001", [5.0])
    last_seen = clock.now - timedelta(seconds=60)
    assert run_connectivity_check(db, now=last_seen + timedelta(seconds=180)) == {"went_offline": 0,
                                                                                  "alerts_raised": 0}
    assert run_connectivity_check(db, now=last_seen + timedelta(seconds=181)) == {"went_offline": 1,
                                                                                  "alerts_raised": 1}
    assert run_connectivity_check(db, now=last_seen + timedelta(seconds=600))["alerts_raised"] == 0  # dedup
    alerts = _all(db, Alert)
    assert len(alerts) == 1, "a device that never connected must not raise offline alarms"
    assert alerts[0].category == AlertCategory.SENSOR_OFFLINE and alerts[0].severity == AlertSeverity.CRITICAL
    device = ok(client.get(f"/api/v1/devices/{setup['device']['id']}", headers=admin_headers))
    assert device["display_status"] == "offline"
    clock.advance(600)
    stream(p, clock, "TEMP-001", [5.0], start_seq=seq)
    db.expire_all()
    status = db.execute(select(DeviceStatus).where(DeviceStatus.device_id == setup["device"]["id"])).scalar_one()
    assert status.connectivity == Connectivity.ONLINE
    assert not _all(db, Alert)[0].is_active


def test_escalation_of_unacknowledged_critical_alerts(client, admin_headers, make_user, db):
    make_user("quality_manager", "qa_user")
    build_monitored_device(client, admin_headers, excursion_delay_seconds=60)
    clock = Clock()
    stream(make_processor(clock), clock, "TEMP-001", [9.0, 9.0, 9.0])
    alert = _all(db, Alert)[0]
    before = _count(db, Notification)
    assert escalate_overdue(db, now=alert.detected_at + timedelta(minutes=14)) == 0
    assert escalate_overdue(db, now=alert.detected_at + timedelta(minutes=16)) == 1
    assert escalate_overdue(db, now=alert.detected_at + timedelta(minutes=30)) == 0  # only once
    db.expire_all()
    assert db.get(Alert, alert.id).escalation_level == 1
    escalated = _all(db, Notification)[before:]
    assert _recipients(db, escalated) == {"admin", "qa_user"}
    assert all(n.title.startswith("ESCALATED") for n in escalated)


# --- late / buffered data --------------------------------------------------------------------------

def test_backfilled_past_excursion_creates_retrospective_record(client, admin_headers, db):
    build_monitored_device(client, admin_headers)
    clock = Clock()
    p = make_processor(clock)
    start = clock.now
    # live: the device reports normally for 5 minutes
    seq = stream(p, clock, "TEMP-001", [5.0] * 5, start_seq=100)
    # a gateway flushes its store-and-forward buffer: an excursion 2 h ago that lasted 10 minutes
    old = start - timedelta(hours=2)
    batch = [reading("TEMP-001", 10 + i, old + timedelta(minutes=i), temp)
             for i, temp in enumerate([5.0, 9.5, 10.0, 11.0, 10.5, 10.0, 9.8, 9.6, 9.2, 9.0, 8.9, 5.0, 5.0, 5.0, 5.0])]
    result = send(p, "TEMP-001", {"readings": batch})
    assert result.accepted == 15 and result.out_of_order == 15
    assert _count(db, Excursion) == 0, "late data never raises a live alarm"
    assert run_retrospective_analysis(db, now=clock.now + timedelta(seconds=10)) == 0, "settling"
    assert run_retrospective_analysis(db, now=clock.now + timedelta(seconds=31)) == 1
    excursion = _all(db, Excursion)[0]
    assert excursion.detection_mode == DetectionMode.RETROSPECTIVE
    assert excursion.started_at == old + timedelta(minutes=1)
    assert excursion.ended_at == old + timedelta(minutes=11)  # recovery delay satisfied by 13 min
    assert excursion.condition_status == ConditionStatus.RECOVERED and excursion.peak_value == 11.0
    alert = _all(db, Alert)[0]
    assert alert.severity == AlertSeverity.WARNING and alert.title.startswith("Retrospective:")
    status = db.execute(select(DeviceStatus)).scalar_one()
    assert status.retro_window_start is None
    assert run_retrospective_analysis(db, now=clock.now + timedelta(minutes=5)) == 0  # processed once
    assert stream(p, clock, "TEMP-001", [5.0], start_seq=seq)


def test_buffered_data_revealing_ongoing_excursion_hands_over_to_live_engine(client, admin_headers, db):
    build_monitored_device(client, admin_headers)
    clock = Clock()
    p = make_processor(clock)
    stream(p, clock, "TEMP-001", [5.0], start_seq=1)
    # network outage: the device buffers 8 minutes of rising temperature and sends it on reconnect
    outage_start = clock.now
    clock.advance(8 * 60)
    buffered = [reading("TEMP-001", 2 + i, outage_start + timedelta(minutes=i), temp)
                for i, temp in enumerate([5.0, 8.6, 9.0, 9.4, 9.9, 10.2, 10.4, 10.6])]
    result = send(p, "TEMP-001", {"readings": buffered})
    assert result.late >= 6 and _count(db, Excursion) == 0
    clock.advance(31)
    assert run_retrospective_analysis(db, now=clock.now) == 1
    excursion = _all(db, Excursion)[0]
    assert excursion.started_at == outage_start + timedelta(minutes=1)
    assert excursion.condition_status == ConditionStatus.ACTIVE and excursion.ended_at is None
    alert = _all(db, Alert)[0]
    assert alert.severity == AlertSeverity.CRITICAL and alert.title.startswith("Delayed detection:")
    state = db.get(DeviceRuleState, (excursion.device_id, Metric.TEMPERATURE))
    assert state.state == RuleStateName.EXCURSION and state.excursion_id == excursion.id
    # live readings continue; the live engine now tracks recovery of the same excursion
    stream(p, clock, "TEMP-001", [10.1, 6.0, 5.5, 5.2], start_seq=10)
    db.expire_all()
    assert _count(db, Excursion) == 1
    excursion = db.get(Excursion, excursion.id)
    assert excursion.condition_status == ConditionStatus.RECOVERED
    assert not db.get(Alert, alert.id).is_active


def test_backfill_corrects_start_of_live_excursion(client, admin_headers, db):
    build_monitored_device(client, admin_headers, excursion_delay_seconds=120)
    clock = Clock()
    p = make_processor(clock)
    t0 = clock.now
    # live readings at t0+5min.. are high; readings for t0..t0+4min were delayed by a repeater
    clock.advance(300)
    stream(p, clock, "TEMP-001", [9.0, 9.1, 9.2, 9.3], start_seq=6)
    live = _all(db, Excursion)[0]
    assert live.started_at == t0 + timedelta(seconds=300)
    send(p, "TEMP-001", {"readings": [reading("TEMP-001", 1 + i, t0 + timedelta(minutes=i), t)
                                      for i, t in enumerate([5.0, 8.7, 8.9, 9.0, 9.1])]})
    clock.advance(31)
    assert run_retrospective_analysis(db, now=clock.now) == 0  # no new record...
    db.expire_all()
    corrected = db.get(Excursion, live.id)
    assert corrected.started_at == t0 + timedelta(minutes=1)  # ...but the true start time
    assert db.execute(select(AuditEvent).where(AuditEvent.action == "excursion.start_corrected")).scalar_one()


def test_connectivity_check_deferred_until_ingestion_is_stable(client, admin_headers, db):
    from app.worker import connectivity_job

    class FakeConsumer:
        healthy = 0.0

        def healthy_for_seconds(self) -> float:
            return self.healthy

    build_monitored_device(client, admin_headers)
    clock = Clock()
    stream(make_processor(clock), clock, "TEMP-001", [5.0])
    db.expire_all()
    status = db.execute(select(DeviceStatus)).scalar_one()
    status.last_seen_at -= timedelta(hours=1)  # silent for an hour, as seen right after an outage
    db.commit()
    consumer = FakeConsumer()
    job = connectivity_job(consumer, grace_seconds=60)  # type: ignore[arg-type]
    consumer.healthy = 20  # backlog still being processed
    assert job(db) is None and _count(db, Alert) == 0
    consumer.healthy = 61
    assert job(db) == {"went_offline": 1, "alerts_raised": 1}
