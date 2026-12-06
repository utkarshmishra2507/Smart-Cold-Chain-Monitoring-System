"""Telemetry ingestion: validation, de-duplication, ordering, timeliness, gateways, heartbeats."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from app.models.alert import Alert
from app.models.device import DeviceEvent, DeviceStatus
from app.models.enums import AlertCategory, Connectivity
from app.models.telemetry import SensorReading
from tests.factories import build_monitored_device, ok, register_device
from tests.helpers import Clock, make_processor, reading, send, stream


def _readings(db):
    db.expire_all()
    return db.execute(select(SensorReading).order_by(SensorReading.recorded_at)).scalars().all()


def _events(db, event_type):
    db.expire_all()
    return db.execute(select(DeviceEvent).where(DeviceEvent.event_type == event_type)).scalars().all()


def test_valid_reading_is_stored_and_device_comes_online(client, admin_headers, db):
    setup = build_monitored_device(client, admin_headers)
    clock = Clock()
    result = send(make_processor(clock), "TEMP-001", reading("TEMP-001", 1, clock.now, 4.6, 51.8))
    assert result.accepted == 1 and result.rejected == 0
    rows = _readings(db)
    assert len(rows) == 1
    r = rows[0]
    assert r.temperature_c == 4.6 and r.humidity_rh == 51.8 and r.is_simulated
    assert r.recorded_at == clock.now and r.received_at == clock.now
    assert r.temperature_status.value == "normal" and r.profile_version_id is not None
    assert r.area_id == setup["area"]["id"]
    device = ok(client.get(f"/api/v1/devices/{setup['device']['id']}", headers=admin_headers))
    assert device["display_status"] in {"online", "warning"} and device["status"]["last_temperature_c"] == 4.6
    assert _events(db, "online")[0].message == "First communication received"


def test_invalid_payloads_are_rejected_and_logged(client, admin_headers, db):
    build_monitored_device(client, admin_headers)
    clock = Clock()
    p = make_processor(clock)
    good = reading("TEMP-001", 1, clock.now)
    bad_cases = [
        b"{not json",
        b"[1,2,3]",
        {**good, "recorded_at": "2026-12-05T05:30:00"},  # naive timestamp
        {**good, "temperature_c": 500},  # physically impossible
        {**good, "temperature_c": "NaN"},
        {**good, "sequence": True},
        {k: v for k, v in good.items() if k != "recorded_at"},
        {**good, "temperature_c": None, "humidity_rh": None},
        {**good, "door_open": "yes"},
    ]
    for case in bad_cases:
        assert send(p, "TEMP-001", case).rejected == 1, case
    assert _readings(db) == []
    assert len(_events(db, "message_rejected")) == len(bad_cases)


def test_unknown_disabled_and_spoofed_devices_are_rejected(client, admin_headers, db):
    setup = build_monitored_device(client, admin_headers)
    register_device(client, admin_headers, setup["area"]["id"], uid="TEMP-002")
    clock = Clock()
    p = make_processor(clock)
    assert send(p, "GHOST-1", reading("GHOST-1", 1, clock.now)).errors == ["unknown device (not registered)"]
    spoof = send(p, "TEMP-001", reading("TEMP-002", 1, clock.now))  # TEMP-001 publishing for TEMP-002
    assert spoof.errors == ["publisher not authorised for this device"]
    ok(client.post(f"/api/v1/devices/{setup['device']['id']}/admin-state", headers=admin_headers,
                   json={"state": "disabled", "reason": "decommissioned"}))
    assert send(p, "TEMP-001", reading("TEMP-001", 1, clock.now)).errors == ["device is disabled"]
    assert _readings(db) == []


def test_duplicate_messages_are_stored_once(client, admin_headers, db):
    build_monitored_device(client, admin_headers)
    clock = Clock()
    p = make_processor(clock)
    message = reading("TEMP-001", 7, clock.now, 5.1)
    assert send(p, "TEMP-001", message).accepted == 1
    again = send(p, "TEMP-001", message)
    assert again.accepted == 0 and again.duplicates == 1
    assert len(_readings(db)) == 1


def test_future_and_too_old_timestamps_rejected(client, admin_headers, db):
    build_monitored_device(client, admin_headers)
    clock = Clock()
    p = make_processor(clock)
    assert send(p, "TEMP-001", reading("TEMP-001", 1, clock.now + timedelta(hours=1))).rejected == 1
    assert send(p, "TEMP-001", reading("TEMP-001", 2, clock.now - timedelta(days=60))).rejected == 1
    assert _readings(db) == []


def test_out_of_order_and_late_readings_are_flagged_and_do_not_alert(client, admin_headers, db):
    build_monitored_device(client, admin_headers, excursion_delay_seconds=0)
    clock = Clock()
    p = make_processor(clock)
    t0 = clock.now
    send(p, "TEMP-001", reading("TEMP-001", 10, t0, 5.0))
    # an older packet (sequence 9) arrives afterwards, out of range: must NOT create a live alert
    send(p, "TEMP-001", reading("TEMP-001", 9, t0 - timedelta(seconds=60), 15.0))
    clock.advance(30)
    # a reading recorded 10 minutes ago arrives now (late), also out of range
    send(p, "TEMP-001", reading("TEMP-001", 11, clock.now - timedelta(seconds=5), 5.2))
    late_reading = reading("TEMP-001", 3, clock.now - timedelta(minutes=10), 14.0)
    send(p, "TEMP-001", late_reading)
    rows = {r.sequence: r for r in _readings(db)}
    assert rows[9].is_out_of_order and rows[3].is_out_of_order and rows[3].is_late
    assert not rows[10].is_late and not rows[11].is_out_of_order
    assert rows[9].temperature_status.value == "high"  # classified for reports, but no live alarm
    assert db.execute(select(func.count()).select_from(Alert)).scalar_one() == 0
    status = db.execute(select(DeviceStatus)).scalar_one()
    assert status.last_temperature_c == 5.2  # current value not regressed by old data
    assert status.retro_window_start is not None  # queued for retrospective analysis


def test_sequence_gap_and_reset_detection(client, admin_headers, db):
    build_monitored_device(client, admin_headers)
    clock = Clock()
    p = make_processor(clock)
    send(p, "TEMP-001", reading("TEMP-001", 1, clock.now))
    clock.advance(60)
    send(p, "TEMP-001", reading("TEMP-001", 2, clock.now))
    clock.advance(60)
    send(p, "TEMP-001", reading("TEMP-001", 7, clock.now))  # 4 missing ≥ threshold 3
    clock.advance(60)
    send(p, "TEMP-001", reading("TEMP-001", 1, clock.now))  # device rebooted
    gap = _events(db, "sequence_gap")
    assert len(gap) == 1 and gap[0].details["missing"] == 4
    assert len(_events(db, "sequence_reset")) == 1
    alert = db.execute(select(Alert)).scalar_one()
    assert alert.category == AlertCategory.MISSING_READINGS and alert.measured_value == 4


def test_gateway_batch_for_child_sensors(client, admin_headers, db):
    setup = build_monitored_device(client, admin_headers)
    gateway = register_device(client, admin_headers, None, uid="GW-001", device_type="gateway")
    register_device(client, admin_headers, setup["area"]["id"], uid="TEMP-201", gateway_id=gateway["id"],
                    communication_protocol="mqtt_via_gateway")
    clock = Clock()
    p = make_processor(clock)
    batch = {"readings": [
        reading("TEMP-201", 2, clock.now, 5.4),
        reading("TEMP-201", 1, clock.now - timedelta(seconds=60), 5.3),
        reading("TEMP-001", 1, clock.now, 5.0),  # not a child of GW-001 → rejected
    ]}
    result = send(p, "GW-001", batch)
    assert result.accepted == 2 and result.rejected == 1
    rows = _readings(db)
    assert [r.sequence for r in rows] == [1, 2]
    assert all(r.via_gateway_id == gateway["id"] for r in rows)
    assert not any(r.is_out_of_order for r in rows)  # batch sorted by recorded time


def test_status_heartbeat_and_last_will(client, admin_headers, db):
    build_monitored_device(client, admin_headers)
    clock = Clock()
    p = make_processor(clock)
    heartbeat = {"device_id": "TEMP-001", "status": "online", "battery_percentage": 64, "signal_strength": -81,
                 "firmware_version": "1.2.3"}
    assert send(p, "TEMP-001", heartbeat, kind="status").accepted == 1
    status = db.execute(select(DeviceStatus)).scalar_one()
    assert status.connectivity == Connectivity.ONLINE and status.battery_percentage == 64
    assert status.firmware_version == "1.2.3"
    send(p, "TEMP-001", {"device_id": "TEMP-001", "status": "offline", "reason": "connection_lost"}, kind="status")
    db.expire_all()
    assert db.execute(select(DeviceStatus)).scalar_one().connectivity == Connectivity.OFFLINE
    assert _events(db, "disconnected")[0].details["reason"] == "connection_lost"
    assert db.execute(select(func.count()).select_from(Alert)).scalar_one() == 0  # alert waits for timeout


def test_unexpected_topics_are_ignored(client, admin_headers, db):
    build_monitored_device(client, admin_headers)
    clock = Clock()
    p = make_processor(clock)
    assert p.handle("other/TEMP-001/telemetry", b"{}").rejected == 1
    assert p.handle("coldchain/TEMP-001/commands", b"{}").rejected == 1
    assert stream(p, clock, "TEMP-001", [5.0, 5.1]) == 3
