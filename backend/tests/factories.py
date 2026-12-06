"""API-level helpers that build infrastructure exactly like a user would (one documented test-only shortcut)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database.session import get_session_factory

ILLUSTRATIVE_2_8 = {
    "temp_min_c": 2.0,
    "temp_max_c": 8.0,
    "humidity_min_rh": 30.0,
    "humidity_max_rh": 70.0,
    "excursion_delay_seconds": 300,
    "recovery_delay_seconds": 120,
    "temp_hysteresis_c": 0.3,
    "humidity_hysteresis_rh": 2.0,
    "measurement_interval_seconds": 60,
    "door_open_alert_seconds": 120,
}


def ok(response, status: int = 200) -> Any:  # type: ignore[no-untyped-def]
    assert response.status_code == status, f"{response.status_code}: {response.text}"
    return response.json() if response.content else None


def create_site(client: TestClient, headers: dict, code: str = "SITE-DEL-001") -> dict:
    return ok(client.post("/api/v1/sites", headers=headers, json={
        "code": code, "name": "Delhi Distribution Centre", "city": "New Delhi", "country": "India",
        "timezone": "Asia/Kolkata"}), 201)


def create_facility(client: TestClient, headers: dict, site_id: int, code: str = "FAC-DEL-WH1") -> dict:
    return ok(client.post("/api/v1/facilities", headers=headers, json={
        "site_id": site_id, "code": code, "name": "Main Warehouse", "facility_type": "warehouse"}), 201)


def create_area(client: TestClient, headers: dict, facility_id: int, code: str = "AREA-CR-001",
                area_type: str = "cold_room") -> dict:
    return ok(client.post("/api/v1/areas", headers=headers, json={
        "facility_id": facility_id, "code": code, "name": f"Area {code}", "area_type": area_type}), 201)


def create_profile(client: TestClient, headers: dict, name: str = "Illustrative 2-8 °C",
                   **overrides: Any) -> dict:
    limits = {**ILLUSTRATIVE_2_8, **overrides}
    return ok(client.post("/api/v1/profiles", headers=headers, json={
        "name": name, "description": "Illustrative test profile", "limits": limits,
        "reason": "initial configuration"}), 201)


def assign_profile(client: TestClient, headers: dict, area_id: int, profile_id: int) -> dict:
    return ok(client.post(f"/api/v1/areas/{area_id}/profile-assignments", headers=headers,
                          json={"profile_id": profile_id, "reason": "commissioning"}), 201)


def register_device(client: TestClient, headers: dict, area_id: int | None, uid: str = "TEMP-001",
                    **overrides: Any) -> dict:
    body = {"device_uid": uid, "name": f"Sensor {uid}", "device_type": "temperature_humidity_sensor",
            "area_id": area_id, "measurement_interval_seconds": 60, "is_simulated": True,
            "manufacturer": "SimuSense", "model": "TH-1", "serial_number": f"SN-{uid}", **overrides}
    return ok(client.post("/api/v1/devices", headers=headers, json=body), 201)


def backdate_commissioning(area_id: int, profile_id: int, hours: float = 24) -> None:
    """Test-only: pretend the area/profile were configured ``hours`` ago.

    The API deliberately refuses to back-date profiles/assignments by more than a few minutes, but
    telemetry tests need to send readings recorded *before* the test started (late data, outages).
    """
    with get_session_factory()() as db:
        delta = timedelta(hours=hours)
        db.execute(text("UPDATE monitoring_profile_versions SET effective_from = effective_from - :d "
                        "WHERE profile_id = :p"), {"d": delta, "p": profile_id})
        db.execute(text("UPDATE profile_assignments SET effective_from = effective_from - :d "
                        "WHERE profile_id = :p AND area_id = :a"), {"d": delta, "p": profile_id, "a": area_id})
        db.commit()


def build_monitored_device(client: TestClient, headers: dict, uid: str = "TEMP-001", *,
                           commissioned_hours_ago: float = 24, **profile_overrides: Any) -> dict:
    site = create_site(client, headers)
    facility = create_facility(client, headers, site["id"])
    area = create_area(client, headers, facility["id"])
    profile = create_profile(client, headers, **profile_overrides)
    assign_profile(client, headers, area["id"], profile["id"])
    if commissioned_hours_ago:
        backdate_commissioning(area["id"], profile["id"], commissioned_hours_ago)
    device = register_device(client, headers, area["id"], uid)
    return {"site": site, "facility": facility, "area": area, "profile": profile, "device": device}
