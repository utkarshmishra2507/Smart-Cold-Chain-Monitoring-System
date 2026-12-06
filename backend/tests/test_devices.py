from __future__ import annotations

from sqlalchemy import select

from app.iot import provisioning
from app.models.audit import AuditEvent
from app.models.device import DeviceCredential
from app.security.passwords import verify_secret
from tests.factories import build_monitored_device, create_area, create_facility, create_site, ok, register_device


class FakeProvisioner:
    enabled = True

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def upsert_device(self, username: str, password: str) -> None:
        self.calls.append(("upsert", username, password))

    def set_enabled(self, username: str, enabled: bool) -> None:
        self.calls.append(("enabled", username, enabled))


def test_register_device_starts_offline_never_connected(client, admin_headers):
    setup = build_monitored_device(client, admin_headers)
    device = setup["device"]
    assert device["display_status"] == "offline"
    assert device["status"]["connectivity"] == "unknown"
    assert "Never connected" in device["warnings"]
    assert device["is_simulated"] is True
    assert device["location"]["site_code"] == "SITE-DEL-001"
    assert device["calibration_status"] == "not_calibrated"


def test_device_id_unique_and_validated(client, admin_headers):
    setup = build_monitored_device(client, admin_headers)
    area_id = setup["area"]["id"]
    dup = client.post("/api/v1/devices", headers=admin_headers, json={
        "device_uid": "TEMP-001", "name": "dup", "device_type": "temperature_sensor", "area_id": area_id})
    assert dup.status_code == 409
    bad = client.post("/api/v1/devices", headers=admin_headers, json={
        "device_uid": "TEMP/001#", "name": "bad", "device_type": "temperature_sensor", "area_id": area_id})
    assert bad.status_code == 422
    no_area = client.post("/api/v1/devices", headers=admin_headers, json={
        "device_uid": "TEMP-777", "name": "x", "device_type": "temperature_sensor"})
    assert no_area.status_code == 422


def test_edit_and_reassign_device_is_audited(client, admin_headers, db):
    setup = build_monitored_device(client, admin_headers)
    device_id = setup["device"]["id"]
    updated = ok(client.patch(f"/api/v1/devices/{device_id}", headers=admin_headers,
                              json={"name": "Cold room probe 1", "reason": "rename"}))
    assert updated["name"] == "Cold room probe 1"
    area2 = create_area(client, admin_headers, setup["facility"]["id"], code="AREA-RF-001", area_type="refrigerator")
    moved = ok(client.post(f"/api/v1/devices/{device_id}/assign", headers=admin_headers,
                           json={"area_id": area2["id"], "reason": "moved to vaccine fridge"}))
    assert moved["location"]["area_code"] == "AREA-RF-001"
    event = db.execute(select(AuditEvent).where(AuditEvent.action == "device.reassigned")).scalar_one()
    assert event.previous_value["area_code"] == "AREA-CR-001" and event.new_value["area_code"] == "AREA-RF-001"
    history = ok(client.get(f"/api/v1/devices/{device_id}/events", headers=admin_headers))
    assert {e["event_type"] for e in history["items"]} >= {"registered", "reassigned"}


def test_disable_and_maintenance_states(client, admin_headers):
    setup = build_monitored_device(client, admin_headers)
    device_id = setup["device"]["id"]
    maint = ok(client.post(f"/api/v1/devices/{device_id}/admin-state", headers=admin_headers,
                           json={"state": "maintenance", "reason": "probe replacement"}))
    assert maint["display_status"] == "maintenance"
    disabled = ok(client.post(f"/api/v1/devices/{device_id}/admin-state", headers=admin_headers,
                              json={"state": "disabled", "reason": "decommissioned"}))
    assert disabled["display_status"] == "disabled"
    assert client.post(f"/api/v1/devices/{device_id}/credentials", headers=admin_headers,
                       json={"reason": "x-test"}).status_code == 422


def test_delete_only_without_history(client, admin_headers):
    setup = build_monitored_device(client, admin_headers)
    extra = register_device(client, admin_headers, setup["area"]["id"], uid="TEMP-099")
    response = client.request("DELETE", f"/api/v1/devices/{extra['id']}", headers=admin_headers,
                              json={"reason": "registered by mistake"})
    assert response.status_code == 204
    assert client.get(f"/api/v1/devices/{extra['id']}", headers=admin_headers).status_code == 404


def test_credentials_issued_once_hashed_and_provisioned(client, admin_headers, db):
    fake = FakeProvisioner()
    provisioning.set_provisioner_override(fake)
    try:
        setup = build_monitored_device(client, admin_headers)
        device_id = setup["device"]["id"]
        first = ok(client.post(f"/api/v1/devices/{device_id}/credentials", headers=admin_headers,
                               json={"reason": "commissioning"}), 201)
        assert first["mqtt_username"] == "TEMP-001" and first["telemetry_topic"] == "coldchain/TEMP-001/telemetry"
        assert fake.calls[0] == ("upsert", "TEMP-001", first["mqtt_password"])
        stored = db.execute(select(DeviceCredential)).scalar_one()
        assert stored.secret_hash != first["mqtt_password"] and verify_secret(first["mqtt_password"], stored.secret_hash)
        second = ok(client.post(f"/api/v1/devices/{device_id}/credentials", headers=admin_headers,
                                json={"reason": "rotation"}), 201)
        assert second["mqtt_password"] != first["mqtt_password"]
        db.expire_all()
        creds = db.execute(select(DeviceCredential).order_by(DeviceCredential.id)).scalars().all()
        assert creds[0].revoked_at is not None and creds[1].revoked_at is None
        audit_blob = str(db.execute(select(AuditEvent.new_value)).scalars().all())
        assert first["mqtt_password"] not in audit_blob and second["mqtt_password"] not in audit_blob
        ok(client.post(f"/api/v1/devices/{device_id}/admin-state", headers=admin_headers,
                       json={"state": "disabled", "reason": "lost device"}))
        assert ("enabled", "TEMP-001", False) in fake.calls
    finally:
        provisioning.set_provisioner_override(None)


def test_gateway_relationship_rules(client, admin_headers):
    site = create_site(client, admin_headers)
    area = create_area(client, admin_headers, create_facility(client, admin_headers, site["id"])["id"])
    gateway = register_device(client, admin_headers, None, uid="GW-001", device_type="gateway")
    sensor = register_device(client, admin_headers, area["id"], uid="TEMP-101", gateway_id=gateway["id"],
                             communication_protocol="mqtt_via_gateway")
    assert sensor["gateway_uid"] == "GW-001"
    other = register_device(client, admin_headers, area["id"], uid="TEMP-102")
    bad = client.post("/api/v1/devices", headers=admin_headers, json={
        "device_uid": "TEMP-103", "name": "x", "device_type": "temperature_sensor", "area_id": area["id"],
        "gateway_id": other["id"], "communication_protocol": "mqtt_via_gateway"})
    assert bad.status_code == 422
    assert client.post(f"/api/v1/devices/{sensor['id']}/credentials", headers=admin_headers,
                       json={"reason": "x-test"}).status_code == 422

    # Moving a directly connected sensor behind the gateway (what the device edit dialog sends)
    # revokes its own broker account, so it cannot bypass the gateway.
    assert client.post(f"/api/v1/devices/{other['id']}/credentials", headers=admin_headers,
                       json={"reason": "initial"}).status_code == 201
    moved = client.patch(f"/api/v1/devices/{other['id']}", headers=admin_headers, json={
        "gateway_id": gateway["id"], "communication_protocol": "mqtt_via_gateway", "reason": "behind dock gateway"})
    assert moved.status_code == 200 and moved.json()["gateway_uid"] == "GW-001"
    events = client.get("/api/v1/audit-events", headers=admin_headers,
                        params={"entity_type": "device", "entity_id": other["id"]}).json()["items"]
    assert {"device.updated", "device.credentials_revoked"} <= {e["action"] for e in events}
    # Gateway without the matching protocol, or a gateway behind a gateway, is refused.
    assert client.patch(f"/api/v1/devices/{other['id']}", headers=admin_headers, json={
        "communication_protocol": "mqtt", "reason": "x-test"}).status_code == 422
    assert client.patch(f"/api/v1/devices/{gateway['id']}", headers=admin_headers, json={
        "gateway_id": gateway["id"], "communication_protocol": "mqtt_via_gateway", "reason": "x-test"}).status_code == 422
    # And back to a direct connection: allowed; new credentials can be issued again.
    direct = client.patch(f"/api/v1/devices/{other['id']}", headers=admin_headers, json={
        "gateway_id": None, "communication_protocol": "mqtt", "reason": "direct again"})
    assert direct.status_code == 200 and direct.json()["gateway_id"] is None
    assert client.post(f"/api/v1/devices/{other['id']}/credentials", headers=admin_headers,
                       json={"reason": "direct again"}).status_code == 201


def test_viewer_cannot_register_devices(client, admin_headers, make_user):
    setup = build_monitored_device(client, admin_headers)
    viewer = make_user("viewer")
    response = client.post("/api/v1/devices", headers=viewer, json={
        "device_uid": "TEMP-555", "name": "x", "device_type": "temperature_sensor", "area_id": setup["area"]["id"]})
    assert response.status_code == 403
    assert client.get("/api/v1/devices", headers=viewer).status_code == 200
    assert client.post(f"/api/v1/devices/{setup['device']['id']}/credentials", headers=viewer,
                       json={"reason": "x-test"}).status_code == 403
