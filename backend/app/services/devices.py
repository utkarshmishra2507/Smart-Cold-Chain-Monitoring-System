"""Device registry: registration, editing, assignment, admin state, credentials, history."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.timeutil import utcnow
from app.iot.provisioning import get_provisioner
from app.models.alert import Alert
from app.models.calibration import CalibrationRecord
from app.models.device import Device, DeviceCredential, DeviceEvent, DeviceRuleState, DeviceStatus
from app.models.enums import AdminState, CommunicationProtocol, DeviceType, RuleStateName
from app.models.excursion import Excursion
from app.models.organization import Facility, MonitoredArea
from app.models.telemetry import SensorReading
from app.security.passwords import generate_device_secret, hash_secret
from app.services import audit, system_settings
from app.services.audit import Actor
from app.services.calibration_status import latest_records
from app.services.device_health import DeviceHealth, evaluate
from app.services.sites import get_area

DEVICE_UID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")
DEVICE_FIELDS = (
    "device_uid", "name", "manufacturer", "model", "serial_number", "device_type", "area_id", "gateway_id",
    "installation_date", "measurement_interval_seconds", "heartbeat_timeout_seconds", "communication_protocol",
    "admin_state", "is_simulated", "firmware_version", "notes",
)
EDITABLE_FIELDS = {
    "name", "manufacturer", "model", "serial_number", "installation_date", "measurement_interval_seconds",
    "heartbeat_timeout_seconds", "firmware_version", "notes", "gateway_id", "communication_protocol",
}


@dataclass
class DeviceView:
    device: Device
    health: DeviceHealth


def get_device(db: Session, device_id: int) -> Device:
    device = db.get(Device, device_id)
    if device is None:
        raise NotFoundError("device not found")
    return device


def get_by_uid(db: Session, device_uid: str) -> Device | None:
    return db.execute(select(Device).where(Device.device_uid == device_uid)).scalar_one_or_none()


def _validate_interval(values: dict[str, Any]) -> None:
    interval = values.get("measurement_interval_seconds")
    if interval is not None and not 5 <= interval <= 86_400:
        raise BusinessRuleError("measurement interval must be between 5 seconds and 24 hours")
    timeout = values.get("heartbeat_timeout_seconds")
    if timeout is not None and interval is not None and timeout < interval:
        raise BusinessRuleError("heartbeat timeout must be at least one measurement interval")


def _validate_gateway(db: Session, device_type: DeviceType, gateway_id: int | None,
                      protocol: CommunicationProtocol) -> None:
    if gateway_id is None:
        if protocol == CommunicationProtocol.MQTT_VIA_GATEWAY:
            raise BusinessRuleError("a gateway must be selected for devices communicating via a gateway")
        return
    if device_type == DeviceType.GATEWAY:
        raise BusinessRuleError("a gateway cannot be attached to another gateway")
    gateway = get_device(db, gateway_id)
    if gateway.device_type != DeviceType.GATEWAY:
        raise BusinessRuleError("selected gateway device is not of type 'gateway'")
    if protocol != CommunicationProtocol.MQTT_VIA_GATEWAY:
        raise BusinessRuleError("communication protocol must be 'mqtt_via_gateway' when a gateway is selected")


def register_device(db: Session, actor: Actor, data: dict[str, Any]) -> Device:
    uid = data["device_uid"].strip()
    if not DEVICE_UID_RE.match(uid):
        raise BusinessRuleError("device ID must be 2-64 characters: letters, digits, '-' or '_' (e.g. TEMP-001)")
    if get_by_uid(db, uid):
        raise ConflictError(f"device ID '{uid}' is already registered")
    data["device_uid"] = uid
    device_type = DeviceType(data["device_type"])
    protocol = CommunicationProtocol(data.get("communication_protocol") or CommunicationProtocol.MQTT)
    _validate_interval(data)
    _validate_gateway(db, device_type, data.get("gateway_id"), protocol)
    if data.get("area_id") is not None:
        area = get_area(db, data["area_id"])
        if not area.is_active:
            raise BusinessRuleError("cannot assign a device to an inactive monitored area")
    elif device_type != DeviceType.GATEWAY:
        raise BusinessRuleError("sensors must be assigned to a monitored area")
    device = Device(created_by_id=actor.user_id, admin_state=AdminState.ACTIVE, communication_protocol=protocol)
    for key, value in data.items():
        if key != "communication_protocol":
            setattr(device, key, value)
    db.add(device)
    db.flush()
    db.add(DeviceStatus(device_id=device.id))
    db.add(DeviceEvent(device_id=device.id, device_uid=device.device_uid, event_type="registered",
                       message="Device registered", details={"by": actor.name}))
    audit.record(db, actor, "device.registered", "device", device.id, entity_label=device.device_uid,
                 new=audit.snapshot(device, DEVICE_FIELDS))
    db.commit()
    db.refresh(device)
    return device


def update_device(db: Session, actor: Actor, device_id: int, data: dict[str, Any], reason: str | None) -> Device:
    device = get_device(db, device_id)
    unknown = set(data) - EDITABLE_FIELDS
    if unknown:
        raise BusinessRuleError(f"fields not editable here: {', '.join(sorted(unknown))}")
    before = audit.snapshot(device, DEVICE_FIELDS)
    merged = {**before, **data}
    _validate_interval({
        "measurement_interval_seconds": merged["measurement_interval_seconds"],
        "heartbeat_timeout_seconds": merged["heartbeat_timeout_seconds"],
    })
    if "gateway_id" in data or "communication_protocol" in data:
        _validate_gateway(db, device.device_type, merged["gateway_id"],
                          CommunicationProtocol(merged["communication_protocol"]))
    was_direct = device.communication_protocol != CommunicationProtocol.MQTT_VIA_GATEWAY
    for key, value in data.items():
        setattr(device, key, CommunicationProtocol(value) if key == "communication_protocol" else value)
    db.flush()
    previous, new = audit.changed_fields(before, audit.snapshot(device, DEVICE_FIELDS))
    if new:
        audit.record(db, actor, "device.updated", "device", device.id, entity_label=device.device_uid,
                     previous=previous, new=new, reason=reason)
    credential = active_credential(db, device.id)
    if was_direct and device.communication_protocol == CommunicationProtocol.MQTT_VIA_GATEWAY and credential:
        # Behind a gateway the sensor must not keep its own broker account (it could bypass the gateway).
        credential.revoked_at = utcnow()
        credential.revoked_by_id = actor.user_id
        if get_provisioner().enabled:
            get_provisioner().set_enabled(credential.mqtt_username, False)
        audit.record(db, actor, "device.credentials_revoked", "device", device.id, entity_label=device.device_uid,
                     previous={"credential_id": credential.id, "secret_hint": f"…{credential.secret_hint}"},
                     new=None, reason="sensor now communicates through a gateway")
    db.commit()
    return device


def _has_active_excursion(db: Session, device_id: int) -> bool:
    return bool(db.execute(
        select(DeviceRuleState.device_id).where(
            DeviceRuleState.device_id == device_id,
            DeviceRuleState.state.in_([RuleStateName.EXCURSION, RuleStateName.RECOVERING]),
        )
    ).first())


def _reset_rule_states(db: Session, device_id: int) -> None:
    for state in db.execute(select(DeviceRuleState).where(DeviceRuleState.device_id == device_id)).scalars():
        state.state = RuleStateName.NORMAL
        state.direction = None
        state.violation_started_at = None
        state.recovery_started_at = None
        state.excursion_id = None


def assign_device(db: Session, actor: Actor, device_id: int, area_id: int, reason: str) -> Device:
    device = get_device(db, device_id)
    if device.admin_state == AdminState.DISABLED:
        raise BusinessRuleError("enable the device before reassigning it")
    area = get_area(db, area_id)
    if not area.is_active:
        raise BusinessRuleError("cannot assign a device to an inactive monitored area")
    if device.area_id == area.id:
        raise BusinessRuleError("device is already assigned to this area")
    if _has_active_excursion(db, device.id):
        raise BusinessRuleError("the device has an active excursion; wait for recovery before reassigning it")
    previous_area = device.area
    device.area_id = area.id
    _reset_rule_states(db, device.id)
    db.add(DeviceEvent(device_id=device.id, device_uid=device.device_uid, event_type="reassigned",
                       message=f"Assigned to {area.code}",
                       details={"from": previous_area.code if previous_area else None, "to": area.code}))
    audit.record(db, actor, "device.reassigned", "device", device.id, entity_label=device.device_uid,
                 previous={"area_id": previous_area.id if previous_area else None,
                           "area_code": previous_area.code if previous_area else None},
                 new={"area_id": area.id, "area_code": area.code}, reason=reason)
    db.commit()
    db.refresh(device)
    return device


def set_admin_state(db: Session, actor: Actor, device_id: int, state: AdminState, reason: str) -> Device:
    if not reason or len(reason.strip()) < 3:
        raise BusinessRuleError("a reason is required")
    device = get_device(db, device_id)
    if device.admin_state == state:
        return device
    if state == AdminState.DISABLED and _has_active_excursion(db, device.id):
        raise BusinessRuleError("the device has an active excursion; use maintenance mode until it has recovered")
    previous_state = device.admin_state
    provisioner = get_provisioner()
    credential = active_credential(db, device.id)
    if state == AdminState.DISABLED:
        if credential and provisioner.enabled:
            provisioner.set_enabled(credential.mqtt_username, False)
        _reset_rule_states(db, device.id)
    elif previous_state == AdminState.DISABLED and credential and provisioner.enabled:
        provisioner.set_enabled(credential.mqtt_username, True)
    device.admin_state = state
    device.admin_state_reason = reason.strip()
    db.add(DeviceEvent(device_id=device.id, device_uid=device.device_uid, event_type=f"admin_{state.value}",
                       message=f"Administrative state changed to {state.value}", details={"reason": reason}))
    audit.record(db, actor, f"device.{state.value}" if state != AdminState.ACTIVE else "device.activated",
                 "device", device.id, entity_label=device.device_uid,
                 previous={"admin_state": previous_state.value}, new={"admin_state": state.value}, reason=reason)
    db.commit()
    return device


def delete_device(db: Session, actor: Actor, device_id: int, reason: str) -> None:
    """Hard delete is only possible for devices registered by mistake (no history at all)."""
    device = get_device(db, device_id)
    history_checks = [
        (SensorReading, SensorReading.device_id), (Excursion, Excursion.device_id), (Alert, Alert.device_id),
        (CalibrationRecord, CalibrationRecord.device_id), (Device, Device.gateway_id),
    ]
    for model, column in history_checks:
        if db.execute(select(func.count()).select_from(model).where(column == device.id)).scalar_one():
            raise ConflictError(
                "device has historical records (readings, alerts, excursions, calibrations or child sensors) "
                "and cannot be deleted; disable it instead",
            )
    snapshot = audit.snapshot(device, DEVICE_FIELDS)
    for credential in db.execute(select(DeviceCredential).where(DeviceCredential.device_id == device.id)).scalars():
        if credential.revoked_at is None and get_provisioner().enabled:
            get_provisioner().set_enabled(credential.mqtt_username, False)
        db.delete(credential)
    db.flush()
    db.execute(DeviceEvent.__table__.delete().where(DeviceEvent.device_id == device.id))
    db.execute(DeviceRuleState.__table__.delete().where(DeviceRuleState.device_id == device.id))
    db.delete(device)  # cascades to the 1:1 device_status row
    audit.record(db, actor, "device.deleted", "device", device_id, entity_label=snapshot["device_uid"],
                 previous=snapshot, reason=reason)
    db.commit()


# --- credentials ---------------------------------------------------------------------------

def active_credential(db: Session, device_id: int) -> DeviceCredential | None:
    return db.execute(
        select(DeviceCredential).where(DeviceCredential.device_id == device_id, DeviceCredential.revoked_at.is_(None))
    ).scalar_one_or_none()


def issue_credentials(db: Session, actor: Actor, device_id: int, reason: str = "issued") -> tuple[DeviceCredential, str]:
    """Generate a new MQTT secret (returned once), revoke the previous one, provision the broker.

    The broker is provisioned *before* commit; if provisioning fails the transaction is rolled
    back and no credential is recorded.
    """
    device = get_device(db, device_id)
    if device.admin_state == AdminState.DISABLED:
        raise BusinessRuleError("cannot issue credentials for a disabled device")
    if device.communication_protocol == CommunicationProtocol.MQTT_VIA_GATEWAY:
        raise BusinessRuleError("this sensor communicates through its gateway; issue credentials to the gateway")
    secret = generate_device_secret()
    now = utcnow()
    previous = active_credential(db, device.id)
    if previous:
        previous.revoked_at = now
        previous.revoked_by_id = actor.user_id
        db.flush()
    provisioner = get_provisioner()
    credential = DeviceCredential(
        device_id=device.id, mqtt_username=device.device_uid, secret_hash=hash_secret(secret),
        secret_hint=secret[-4:], broker_provisioned=provisioner.enabled, created_by_id=actor.user_id,
    )
    db.add(credential)
    db.flush()
    try:
        provisioner.upsert_device(device.device_uid, secret)
    except Exception:
        db.rollback()
        raise
    audit.record(db, actor, "device.credentials_issued", "device", device.id, entity_label=device.device_uid,
                 previous={"credential_id": previous.id} if previous else None,
                 new={"credential_id": credential.id, "mqtt_username": credential.mqtt_username,
                      "secret_hint": f"…{credential.secret_hint}", "broker_provisioned": credential.broker_provisioned},
                 reason=reason)
    db.commit()
    return credential, secret


# --- queries -------------------------------------------------------------------------------

def list_devices(
    db: Session,
    *,
    site_id: int | None = None,
    area_id: int | None = None,
    device_type: DeviceType | None = None,
    include_disabled: bool = True,
    search: str | None = None,
) -> list[DeviceView]:
    stmt = select(Device).outerjoin(MonitoredArea, Device.area_id == MonitoredArea.id).outerjoin(Facility)
    if site_id is not None:
        stmt = stmt.where(Facility.site_id == site_id)
    if area_id is not None:
        stmt = stmt.where(Device.area_id == area_id)
    if device_type is not None:
        stmt = stmt.where(Device.device_type == device_type)
    if not include_disabled:
        stmt = stmt.where(Device.admin_state != AdminState.DISABLED)
    if search:
        like = f"%{search}%"
        stmt = stmt.where(or_(Device.device_uid.ilike(like), Device.name.ilike(like),
                              Device.serial_number.ilike(like)))
    devices = list(db.execute(stmt.order_by(Device.device_uid)).unique().scalars())
    return build_views(db, devices)


def build_views(db: Session, devices: list[Device]) -> list[DeviceView]:
    settings_values = system_settings.get_all(db, use_cache=True)
    calibrations = latest_records(db, [d.id for d in devices]) if devices else {}
    today: date = utcnow().date()
    views = []
    for device in devices:
        record = calibrations.get(device.id)
        views.append(DeviceView(device, evaluate(device, device.status, record.due_on if record else None,
                                                 settings_values, today)))
    return views


def device_events(db: Session, device_id: int, limit: int = 100, offset: int = 0) -> tuple[list[DeviceEvent], int]:
    get_device(db, device_id)
    total = db.execute(select(func.count()).select_from(DeviceEvent).where(DeviceEvent.device_id == device_id)
                       ).scalar_one()
    rows = db.execute(
        select(DeviceEvent).where(DeviceEvent.device_id == device_id)
        .order_by(DeviceEvent.occurred_at.desc(), DeviceEvent.id.desc()).limit(limit).offset(offset)
    ).scalars().all()
    return list(rows), total
