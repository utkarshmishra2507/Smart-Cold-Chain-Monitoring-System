"""Reports (JSON/CSV/PDF), settings, system info and simulator control."""

from __future__ import annotations

import csv
import io
import json

import httpx
import pytest

from app.core.config import get_settings
from tests.factories import build_monitored_device, ok
from tests.helpers import Clock, make_processor, stream


@pytest.fixture
def monitored_with_excursion(client, admin_headers):  # type: ignore[no-untyped-def]
    setup = build_monitored_device(client, admin_headers, excursion_delay_seconds=60, recovery_delay_seconds=60)
    clock = Clock()
    start = clock.now
    p = make_processor(clock)
    seq = stream(p, clock, "TEMP-001", [5.0, 5.1, 9.0, 9.5, 9.8, 5.0, 5.0, 5.0])
    clock.advance(20 * 60)  # data gap
    stream(p, clock, "TEMP-001", [5.2, 5.3], start_seq=seq)
    return setup, start, clock.now


def _params(setup, start, end, **extra):  # type: ignore[no-untyped-def]
    return {"device_id": setup["device"]["id"], "from": start.isoformat(), "to": end.isoformat(), **extra}


def test_temperature_report_json_csv_pdf(client, admin_headers, make_user, monitored_with_excursion):
    setup, start, end = monitored_with_excursion
    viewer = make_user("viewer")
    params = _params(setup, start, end, tz="Asia/Kolkata")
    data = ok(client.get("/api/v1/reports/temperature", headers=viewer, params=params))
    assert data["title"] == "Temperature History Report" and data["timezone"] == "Asia/Kolkata"
    assert data["generated_by"] == "viewer_user" and data["total_rows"] == 10 and data["contains_simulated"]
    assert any("SIMULATED" in n for n in data["notes"]) and any("does not determine" in n for n in data["notes"])
    summary = {s["label"]: s["value"] for s in data["summary"]}
    assert "10 readings" in summary["TEMP-001"] and "3 reading(s) outside limits" in summary["TEMP-001"]
    assert "EXC-" in summary["Excursions in period"]
    first = data["rows"][0]
    assert first["limit_min"] == 2.0 and first["limit_max"] == 8.0 and first["simulated"] is True

    r = client.get("/api/v1/reports/temperature", headers=viewer, params={**params, "format": "csv"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    text = r.content.decode("utf-8-sig")
    lines = text.splitlines()
    assert lines[0] == "# Temperature History Report"
    assert any(line.startswith("# Generated: ") and "(Asia/Kolkata)" in line for line in lines)
    assert any(line.startswith("# Timezone: Asia/Kolkata") for line in lines)
    body = [line for line in lines if not line.startswith("#")]
    rows = list(csv.reader(io.StringIO("\n".join(body))))
    assert rows[0][0] == "Device" and len(rows) == 11

    r = client.get("/api/v1/reports/temperature", headers=viewer, params={**params, "format": "pdf"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-") and len(r.content) > 3000

    audit = ok(client.get("/api/v1/audit-events", headers=admin_headers, params={"action": "report.generated"}))
    formats = sorted(e["new_value"]["format"] for e in audit["items"])
    assert formats == ["csv", "json", "pdf"] and all(e["actor_name"] == "viewer_user" for e in audit["items"])


def test_all_report_types_render_in_every_format(client, admin_headers, monitored_with_excursion):
    setup, start, end = monitored_with_excursion
    queries = {
        "humidity": _params(setup, start, end),
        "excursions": {"from": start.isoformat(), "to": end.isoformat()},
        "device-status": {},
        "audit": {"from": start.isoformat()},
    }
    for report_type, params in queries.items():
        for fmt in ("json", "csv", "pdf"):
            r = client.get(f"/api/v1/reports/{report_type}", headers=admin_headers, params={**params, "format": fmt})
            assert r.status_code == 200, (report_type, fmt, r.text[:300])
    excursions = ok(client.get("/api/v1/reports/excursions", headers=admin_headers, params=queries["excursions"]))
    assert excursions["total_rows"] == 1 and excursions["rows"][0]["condition"] == "recovered"
    status = ok(client.get("/api/v1/reports/device-status", headers=admin_headers))
    assert status["rows"][0]["status"] == "online"
    audit = ok(client.get("/api/v1/reports/audit", headers=admin_headers, params=queries["audit"]))
    assert any("not validated or certified" in n for n in audit["notes"])
    chain = {s["label"]: s["value"] for s in audit["summary"]}["Hash chain verification"]
    assert chain.startswith("VALID")


def test_report_permissions_and_validation(client, admin_headers, make_user, monitored_with_excursion):
    setup, start, end = monitored_with_excursion
    viewer = make_user("viewer")
    operator = make_user("operator")
    assert client.get("/api/v1/reports/audit", headers=viewer).status_code == 403
    assert client.get("/api/v1/reports/audit", headers=operator).status_code == 403
    assert client.get("/api/v1/reports/temperature", headers=viewer).status_code == 422  # no device/area
    r = client.get("/api/v1/reports/temperature", headers=viewer, params=_params(setup, start, end, tz="Mars/Base"))
    assert r.status_code == 422 and "timezone" in r.json()["detail"]
    assert client.get("/api/v1/reports/nonsense", headers=viewer).status_code == 422
    r = client.get("/api/v1/reports/temperature", headers=viewer, params=_params(setup, end, start))
    assert r.status_code == 422


def test_csv_cells_are_protected_against_formula_injection(client, admin_headers):
    from app.services.reports import _csv_safe

    assert _csv_safe("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert _csv_safe("@SUM(A1)") == "'@SUM(A1)"
    assert _csv_safe(-20.5) == -20.5  # numbers untouched
    assert _csv_safe(True) == "yes" and _csv_safe(None) == ""


def test_area_report_includes_all_devices(client, admin_headers):
    from tests.factories import register_device

    setup = build_monitored_device(client, admin_headers)
    register_device(client, admin_headers, setup["area"]["id"], uid="TEMP-002")
    clock = Clock()
    start = clock.now
    p = make_processor(clock)
    stream(p, clock, "TEMP-001", [5.0, 5.1])
    stream(p, clock, "TEMP-002", [4.0, 4.1])
    data = ok(client.get("/api/v1/reports/temperature", headers=admin_headers, params={
        "area_id": setup["area"]["id"], "from": start.isoformat(), "to": clock.now.isoformat()}))
    assert {r["device"] for r in data["rows"]} == {"TEMP-001", "TEMP-002"}


# --- settings & system info ---------------------------------------------------------------------------

def test_settings_read_update_rbac_and_audit(client, admin_headers, make_user):
    operator = make_user("operator")
    items = {i["key"]: i for i in ok(client.get("/api/v1/settings", headers=operator))["items"]}
    assert items["low_battery_threshold_pct"]["value"] == 20
    change = {"changes": {"low_battery_threshold_pct": 25}, "reason": "Battery vendor recommendation"}
    assert client.put("/api/v1/settings", headers=operator, json=change).status_code == 403
    updated = {i["key"]: i for i in ok(client.put("/api/v1/settings", headers=admin_headers, json=change))["items"]}
    assert updated["low_battery_threshold_pct"]["value"] == 25
    bad = client.put("/api/v1/settings", headers=admin_headers,
                     json={"changes": {"report_timezone": "Nowhere/City"}, "reason": "test"})
    assert bad.status_code == 422
    event = ok(client.get("/api/v1/audit-events", headers=admin_headers, params={"entity_type": "system_settings"}))
    assert event["items"][0]["reason"] == "Battery vendor recommendation"


def test_system_info_reports_real_availability(client, admin_headers, db):
    info = ok(client.get("/api/v1/system/info", headers=admin_headers))
    assert info["worker"]["status"] == "unknown"  # no worker heartbeat in tests: not faked as running
    assert info["email"]["configured"] is False and info["sms"]["configured"] is False
    assert info["simulator"]["configured"] is False
    assert "Not validated or certified" in info["compliance_notice"]
    from sqlalchemy.dialects.postgresql import insert

    from app.core.timeutil import utcnow
    from app.models.settings import ServiceHeartbeat

    db.execute(insert(ServiceHeartbeat).values(name="worker", last_seen_at=utcnow(), details={"mqtt_connected": True}))
    db.commit()
    assert ok(client.get("/api/v1/system/info", headers=admin_headers))["worker"]["status"] == "running"


# --- simulator control ----------------------------------------------------------------------------------

class FakeSimulatorTransport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict | None, dict]] = []

    def __call__(self, method, url, headers=None, json=None, timeout=None):  # type: ignore[no-untyped-def]
        self.calls.append((method, url, json, headers or {}))
        if url.endswith("/scenarios"):
            body = [{"name": "normal"}, {"name": "high_temperature"}]
        elif url.endswith("/devices"):
            body = []
        else:
            body = {"device_id": url.split("/")[-2], "running": True, "simulated": True}
        return httpx.Response(200, json=body, request=httpx.Request(method, url))


@pytest.fixture
def fake_simulator(monkeypatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("SIMULATOR_CONTROL_URL", "http://simulator:8090")
    monkeypatch.setenv("SIMULATOR_CONTROL_TOKEN", "sim-token-0123456789abcdef")
    get_settings.cache_clear()
    transport = FakeSimulatorTransport()
    monkeypatch.setattr(httpx, "request", transport)
    yield transport
    get_settings.cache_clear()


def test_simulator_unavailable_is_reported_not_faked(client, admin_headers):
    status = ok(client.get("/api/v1/simulator", headers=admin_headers))
    assert status["available"] is False and "not configured" in status["reason"]
    setup = build_monitored_device(client, admin_headers)
    r = client.post(f"/api/v1/simulator/devices/{setup['device']['id']}/start", headers=admin_headers, json={})
    assert r.status_code == 503


def test_simulator_start_rotates_credentials_and_hides_secret(client, admin_headers, make_user, fake_simulator):
    operator = make_user("operator")
    setup = build_monitored_device(client, admin_headers)
    did = setup["device"]["id"]
    assert client.get("/api/v1/simulator", headers=operator).status_code == 403
    assert ok(client.get("/api/v1/simulator", headers=admin_headers))["available"] is True
    r = client.post(f"/api/v1/simulator/devices/{did}/start", headers=admin_headers,
                    json={"scenario": "high_temperature", "interval_seconds": 5})
    response_text = r.text
    assert r.status_code == 200
    method, url, payload, headers = fake_simulator.calls[-1]
    assert url == "http://simulator:8090/devices/TEMP-001/start" and headers["X-Simulator-Token"]
    assert payload["username"] == "TEMP-001" and len(payload["password"]) >= 24
    assert payload["nominal_temp_c"] == 5.0 and payload["scenario"] == "high_temperature"
    assert payload["password"] not in response_text  # the secret never reaches the browser
    device = ok(client.get(f"/api/v1/devices/{did}", headers=admin_headers))
    assert device["has_active_credentials"] is True
    ok(client.post(f"/api/v1/simulator/devices/{did}/scenario", headers=admin_headers, json={"scenario": "normal"}))
    ok(client.post(f"/api/v1/simulator/devices/{did}/stop", headers=admin_headers))
    events = ok(client.get("/api/v1/audit-events", headers=admin_headers, params={"q": "simulator"}))["items"]
    assert {"simulator.started", "simulator.scenario_changed", "simulator.stopped"} <= {e["action"] for e in events}
    assert all(payload["password"] not in json.dumps(e) for e in events)


def test_simulator_refuses_real_devices(client, admin_headers, fake_simulator):
    from tests.factories import register_device

    setup = build_monitored_device(client, admin_headers)
    real = register_device(client, admin_headers, setup["area"]["id"], uid="REAL-001", is_simulated=False)
    r = client.post(f"/api/v1/simulator/devices/{real['id']}/start", headers=admin_headers, json={})
    assert r.status_code == 422 and "simulated" in r.json()["detail"]
    assert not any("/start" in c[1] for c in fake_simulator.calls)
