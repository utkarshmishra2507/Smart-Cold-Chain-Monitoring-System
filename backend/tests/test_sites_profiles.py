from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models.audit import AuditEvent
from app.services import profiles as profile_service
from tests.factories import (
    ILLUSTRATIVE_2_8,
    assign_profile,
    create_area,
    create_facility,
    create_profile,
    create_site,
    ok,
)


def test_site_facility_area_hierarchy(client, admin_headers):
    site = create_site(client, admin_headers)
    assert site["code"] == "SITE-DEL-001" and site["timezone"] == "Asia/Kolkata"
    facility = create_facility(client, admin_headers, site["id"])
    area = create_area(client, admin_headers, facility["id"])
    assert area["site_code"] == "SITE-DEL-001" and area["current_profile"] is None
    tree = ok(client.get("/api/v1/hierarchy", headers=admin_headers))
    assert tree[0]["facilities"][0]["areas"][0]["area"]["code"] == "AREA-CR-001"


def test_codes_are_validated_and_unique(client, admin_headers):
    create_site(client, admin_headers)
    assert client.post("/api/v1/sites", headers=admin_headers,
                       json={"code": "SITE-DEL-001", "name": "dup"}).status_code == 409
    assert client.post("/api/v1/sites", headers=admin_headers,
                       json={"code": "bad code!", "name": "x"}).status_code == 422
    assert client.post("/api/v1/sites", headers=admin_headers,
                       json={"code": "SITE-X-01", "name": "x", "timezone": "Mars/Base"}).status_code == 422


def test_site_edit_is_audited(client, admin_headers, db):
    site = create_site(client, admin_headers)
    ok(client.patch(f"/api/v1/sites/{site['id']}", headers=admin_headers,
                    json={"name": "Delhi DC (renamed)", "reason": "rebranding"}))
    event = db.execute(select(AuditEvent).where(AuditEvent.action == "site.updated")).scalar_one()
    assert event.previous_value == {"name": "Delhi Distribution Centre"}
    assert event.new_value == {"name": "Delhi DC (renamed)"} and event.reason == "rebranding"


def test_operator_and_viewer_cannot_manage_sites(client, make_user):
    for role in ("operator", "viewer", "quality_manager"):
        headers = make_user(role)
        assert client.post("/api/v1/sites", headers=headers, json={"code": "SITE-ZZ-1", "name": "x"}).status_code == 403
        assert client.get("/api/v1/sites", headers=headers).status_code == 200


def test_profile_versioning_preserves_history(client, admin_headers, db):
    profile = create_profile(client, admin_headers)
    assert profile["current_version"]["version"] == 1
    v2 = ok(client.post(f"/api/v1/profiles/{profile['id']}/versions", headers=admin_headers, json={
        "limits": {**ILLUSTRATIVE_2_8, "temp_max_c": 7.5}, "reason": "tightened per updated SOP"}), 201)
    assert v2["version"] == 2
    versions = ok(client.get(f"/api/v1/profiles/{profile['id']}/versions", headers=admin_headers))
    assert [v["temp_max_c"] for v in versions] == [7.5, 8.0]  # newest first, old version kept
    event = db.execute(select(AuditEvent).where(AuditEvent.action == "profile.version_created")).scalar_one()
    assert event.previous_value["temp_max_c"] == 8.0 and event.new_value["temp_max_c"] == 7.5
    assert event.reason == "tightened per updated SOP"


def test_profile_change_requires_reason_and_valid_limits(client, admin_headers):
    profile = create_profile(client, admin_headers)
    assert client.post(f"/api/v1/profiles/{profile['id']}/versions", headers=admin_headers,
                       json={"limits": ILLUSTRATIVE_2_8}).status_code == 422
    bad = client.post(f"/api/v1/profiles/{profile['id']}/versions", headers=admin_headers,
                      json={"limits": {**ILLUSTRATIVE_2_8, "temp_min_c": 9}, "reason": "oops"})
    assert bad.status_code == 422
    backdated = client.post(f"/api/v1/profiles/{profile['id']}/versions", headers=admin_headers, json={
        "limits": ILLUSTRATIVE_2_8, "reason": "x-back",
        "effective_from": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()})
    assert backdated.status_code == 422


def test_scheduled_version_and_effective_lookup(client, admin_headers, db):
    profile = create_profile(client, admin_headers)
    future = datetime.now(timezone.utc) + timedelta(hours=2)
    ok(client.post(f"/api/v1/profiles/{profile['id']}/versions", headers=admin_headers, json={
        "limits": {**ILLUSTRATIVE_2_8, "temp_max_c": 6.0}, "reason": "scheduled change",
        "effective_from": future.isoformat()}), 201)
    now_version = profile_service.version_effective_at(db, profile["id"], datetime.now(timezone.utc))
    later_version = profile_service.version_effective_at(db, profile["id"], future + timedelta(minutes=1))
    assert now_version.temp_max_c == 8.0 and later_version.temp_max_c == 6.0


def test_profile_assignment_history(client, admin_headers, db):
    site = create_site(client, admin_headers)
    area = create_area(client, admin_headers, create_facility(client, admin_headers, site["id"])["id"])
    p1 = create_profile(client, admin_headers, name="Profile A")
    p2 = create_profile(client, admin_headers, name="Profile B", temp_min_c=-25, temp_max_c=-15)
    assign_profile(client, admin_headers, area["id"], p1["id"])
    assert client.post(f"/api/v1/areas/{area['id']}/profile-assignments", headers=admin_headers,
                       json={"profile_id": p1["id"], "reason": "again"}).status_code == 422
    ok(client.post(f"/api/v1/areas/{area['id']}/profile-assignments", headers=admin_headers, json={
        "profile_id": p2["id"], "reason": "converted to freezer"}), 201)
    history = ok(client.get(f"/api/v1/areas/{area['id']}/profile-assignments", headers=admin_headers))
    assert [h["profile_name"] for h in history] == ["Profile B", "Profile A"]
    assert history[1]["effective_to"] is not None and history[0]["effective_to"] is None
    current = ok(client.get(f"/api/v1/areas/{area['id']}", headers=admin_headers))["current_profile"]
    assert current["profile_name"] == "Profile B"
    version = profile_service.version_for_area(db, area["id"], datetime.now(timezone.utc))
    assert version.temp_max_c == -15


def test_operator_cannot_change_profiles(client, admin_headers, make_user):
    profile = create_profile(client, admin_headers)
    operator = make_user("operator")
    assert client.post(f"/api/v1/profiles/{profile['id']}/versions", headers=operator,
                       json={"limits": ILLUSTRATIVE_2_8, "reason": "nope"}).status_code == 403


def test_sample_data_seed_is_idempotent_and_creates_no_readings(client, admin_headers, db):
    from sqlalchemy import func

    from app.models.telemetry import SensorReading
    from app.services import sample_data

    sample_data.seed(db)
    sample_data.seed(db)
    devices = ok(client.get("/api/v1/devices", headers=admin_headers))
    assert {d["device_uid"] for d in devices} == {"SIM-CR-001", "SIM-VR-001", "SIM-FZ-001"}
    assert all(d["is_simulated"] and d["display_status"] == "offline" for d in devices)
    assert db.execute(select(func.count()).select_from(SensorReading)).scalar_one() == 0
