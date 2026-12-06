"""Calibration records, dashboard colours/summary and chart series (gaps, limits, excursion shading)."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from app.models.alert import Alert
from app.models.enums import AlertCategory
from app.rules.device_conditions import run_calibration_checks
from tests.factories import build_monitored_device, create_area, ok, register_device
from tests.helpers import Clock, make_processor, reading, send, stream


def _cal(calibrated_on: date, due_on: date, **extra):  # type: ignore[no-untyped-def]
    return {"calibrated_on": calibrated_on.isoformat(), "due_on": due_on.isoformat(), "provider": "Accredited Lab Ltd",
            "certificate_reference": "CERT-2026-0042", "result": "pass", "accuracy": "±0.3 °C",
            "measurement_results": [{"reference": 5.0, "measured": 5.2}, {"reference": -20.0, "measured": -20.1}],
            **extra}


# --- calibration -------------------------------------------------------------------------------------

def test_calibration_records_rbac_validation_and_audit(client, admin_headers, make_user, db):
    operator = make_user("operator")
    qa = make_user("quality_manager")
    setup = build_monitored_device(client, admin_headers)
    url = f"/api/v1/devices/{setup['device']['id']}/calibration-records"
    today = date.today()
    assert client.post(url, headers=operator, json=_cal(today, today + timedelta(days=365))).status_code == 403
    r = client.post(url, headers=qa, json=_cal(today + timedelta(days=1), today + timedelta(days=365)))
    assert r.status_code == 422 and "future" in r.json()["detail"]
    r = client.post(url, headers=qa, json=_cal(today, today))
    assert r.status_code == 422 and "after the calibration date" in r.json()["detail"]
    record = ok(client.post(url, headers=qa, json=_cal(today - timedelta(days=10), today + timedelta(days=355))), 201)
    assert record["measurement_results"][0] == {"reference": 5.0, "measured": 5.2, "error": 0.2, "unit": "°C"}
    assert ok(client.get(url, headers=operator))[0]["certificate_reference"] == "CERT-2026-0042"
    device = ok(client.get(f"/api/v1/devices/{setup['device']['id']}", headers=operator))
    assert device["calibration_status"] == "valid" and "No calibration record" not in device["warnings"]

    # corrections need a reason and keep the old value in the audit trail
    patch_url = f"/api/v1/calibration-records/{record['id']}"
    assert client.patch(patch_url, headers=qa, json={"certificate_reference": "CERT-2026-0043"}).status_code == 422
    fixed = ok(client.patch(patch_url, headers=qa, json={"certificate_reference": "CERT-2026-0043",
                                                         "reason": "Typo in certificate number"}))
    assert fixed["certificate_reference"] == "CERT-2026-0043"
    events = ok(client.get("/api/v1/audit-events", headers=admin_headers,
                           params={"action": "calibration.corrected"}))["items"]
    assert events[0]["previous_value"]["certificate_reference"] == "CERT-2026-0042"
    assert events[0]["reason"] == "Typo in certificate number"


def test_calibration_overview_and_due_alerts(client, admin_headers, db):
    setup = build_monitored_device(client, admin_headers)
    area_id = setup["area"]["id"]
    due_soon = register_device(client, admin_headers, area_id, uid="TEMP-002")
    never = register_device(client, admin_headers, area_id, uid="TEMP-003")
    today = date.today()
    cal = lambda dev, c, d: ok(client.post(f"/api/v1/devices/{dev}/calibration-records",  # noqa: E731
                                           headers=admin_headers, json=_cal(c, d)), 201)
    cal(setup["device"]["id"], today - timedelta(days=400), today - timedelta(days=35))  # overdue
    cal(due_soon["id"], today - timedelta(days=350), today + timedelta(days=15))  # due soon
    rows = ok(client.get("/api/v1/calibration", headers=admin_headers))
    assert [(r["device_uid"], r["status"]) for r in rows] == [
        ("TEMP-001", "overdue"), ("TEMP-002", "due_soon"), ("TEMP-003", "not_calibrated")]
    assert rows[0]["days_until_due"] == -35
    assert ok(client.get("/api/v1/calibration", headers=admin_headers, params={"status": "overdue"}))[0][
        "device_id"] == setup["device"]["id"]
    assert never["id"]

    assert run_calibration_checks(db) == 2
    db.expire_all()
    categories = {a.category: a for a in db.execute(select(Alert)).unique().scalars()}
    assert categories[AlertCategory.CALIBRATION_OVERDUE].severity.value == "warning"
    assert categories[AlertCategory.CALIBRATION_DUE].severity.value == "info"
    # a new certificate clears the overdue condition
    cal(setup["device"]["id"], today, today + timedelta(days=365))
    run_calibration_checks(db)
    db.expire_all()
    overdue = db.execute(select(Alert).where(Alert.category == AlertCategory.CALIBRATION_OVERDUE)).scalar_one()
    assert not overdue.is_active


# --- dashboard ----------------------------------------------------------------------------------------

def _tile(client, headers, uid):  # type: ignore[no-untyped-def]
    overview = ok(client.get("/api/v1/monitoring/overview", headers=headers))
    for area in overview["areas"]:
        for d in area["devices"]:
            if d["device_uid"] == uid:
                return area, d
    raise AssertionError(uid)


def test_overview_colours_follow_real_state(client, admin_headers, make_user):
    viewer = make_user("viewer")
    setup = build_monitored_device(client, admin_headers, excursion_delay_seconds=180)
    area, tile = _tile(client, viewer, "TEMP-001")
    assert tile["color"] == "grey" and "Never connected" in tile["warnings"]  # registered ≠ online
    assert area["color"] == "grey"
    clock = Clock()
    p = make_processor(clock)
    seq = stream(p, clock, "TEMP-001", [5.0])
    area, tile = _tile(client, viewer, "TEMP-001")
    assert (tile["color"], area["color"]) == ("green", "green")
    assert area["profile"]["temp_max_c"] == 8.0
    seq = stream(p, clock, "TEMP-001", [9.0], start_seq=seq)
    area, tile = _tile(client, viewer, "TEMP-001")
    assert tile["color"] == "amber" and tile["temperature_status"] == "high"
    assert "within persistence delay" in tile["reasons"][0]
    stream(p, clock, "TEMP-001", [9.2, 9.3, 9.4], start_seq=seq)
    area, tile = _tile(client, viewer, "TEMP-001")
    assert (tile["color"], area["color"]) == ("red", "red") and tile["active_excursion"]["code"].startswith("EXC-")
    assert area["active_alerts"] == 1

    empty = create_area(client, admin_headers, setup["facility"]["id"], code="AREA-EMPTY-1")
    overview = ok(client.get("/api/v1/monitoring/overview", headers=viewer))
    empty_tile = next(a for a in overview["areas"] if a["id"] == empty["id"])
    assert empty_tile["color"] == "grey" and empty_tile["reasons"] == ["No sensor assigned"]

    summary = ok(client.get("/api/v1/monitoring/summary", headers=viewer))
    assert summary["excursions"]["active"] == 1 and summary["alerts"]["active_critical"] == 1
    assert summary["devices"]["total"] == 1 and summary["devices"]["simulated"] == 1
    assert summary["areas"]["red"] == 1 and summary["areas"]["grey"] == 1


def test_area_without_profile_is_grey_not_green(client, admin_headers):
    setup = build_monitored_device(client, admin_headers)
    other = create_area(client, admin_headers, setup["facility"]["id"], code="AREA-NOPROF-1")
    register_device(client, admin_headers, other["id"], uid="TEMP-050")
    clock = Clock()
    stream(make_processor(clock), clock, "TEMP-050", [25.0])
    area, _ = _tile(client, admin_headers, "TEMP-050")
    assert area["color"] == "grey" and "No monitoring profile" in area["reasons"][0]


# --- series -------------------------------------------------------------------------------------------

def test_series_breaks_lines_at_gaps_and_returns_limits_and_excursions(client, admin_headers, make_user):
    viewer = make_user("viewer")
    setup = build_monitored_device(client, admin_headers, excursion_delay_seconds=120)
    clock = Clock()
    p = make_processor(clock)
    start = clock.now
    seq = stream(p, clock, "TEMP-001", [5.0, 5.1, 5.2, 5.1])
    clock.advance(30 * 60)  # 30-minute outage
    stream(p, clock, "TEMP-001", [9.0, 9.2, 9.4, 9.5, 5.0, 5.0, 5.0], start_seq=seq + 30)
    did = setup["device"]["id"]
    params = {"device_id": did, "from": (start - timedelta(minutes=1)).isoformat(),
              "to": (clock.now + timedelta(minutes=1)).isoformat()}
    s = ok(client.get("/api/v1/readings/series", headers=viewer, params=params))
    assert s["bucket_seconds"] is None and s["reading_count"] == 11 and s["is_simulated"]
    assert "SIMULATED DATA" in s["notes"][0]
    gap_markers = [pt for pt in s["points"] if pt.get("gap")]
    assert len(gap_markers) == 1 and "temperature_c" not in gap_markers[0]
    assert len(s["gaps"]) == 1
    assert s["limits"][0]["temp_min_c"] == 2.0 and s["limits"][0]["temp_max_c"] == 8.0
    assert len(s["excursions"]) == 1 and s["excursions"][0]["condition_status"] == "recovered"

    # a 7-day window is bucketed and still reports the gap
    params.update({"from": (clock.now - timedelta(days=7)).isoformat(), "to": clock.now.isoformat(),
                   "bucket": "auto"})
    s = ok(client.get("/api/v1/readings/series", headers=viewer, params=params))
    assert s["bucket_seconds"] == 900 and s["reading_count"] == 11
    assert all("temperature_max_c" in pt for pt in s["points"] if not pt.get("gap"))

    r = client.get("/api/v1/readings/series", headers=viewer,
                   params={"device_id": did, "from": clock.now.isoformat(), "to": start.isoformat()})
    assert r.status_code == 422
    page = ok(client.get("/api/v1/readings", headers=viewer, params={
        "device_id": did, "from": (start - timedelta(minutes=1)).isoformat(),
        "to": (clock.now + timedelta(minutes=1)).isoformat(), "limit": 5}))
    assert page["total"] == 11 and len(page["items"]) == 5 and page["items"][0]["recorded_at"] > page["items"][4][
        "recorded_at"]


def test_late_readings_are_visible_in_table(client, admin_headers):
    setup = build_monitored_device(client, admin_headers)
    clock = Clock()
    p = make_processor(clock)
    send(p, "TEMP-001", reading("TEMP-001", 2, clock.now))
    send(p, "TEMP-001", reading("TEMP-001", 1, clock.now - timedelta(minutes=10)))
    page = ok(client.get("/api/v1/readings", headers=admin_headers, params={
        "device_id": setup["device"]["id"], "from": (clock.now - timedelta(hours=1)).isoformat(),
        "to": (clock.now + timedelta(minutes=1)).isoformat()}))
    late = next(r for r in page["items"] if r["sequence"] == 1)
    assert late["is_late"] and late["is_out_of_order"]
