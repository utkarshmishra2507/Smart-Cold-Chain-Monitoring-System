"""Calibration records.

The application *documents* calibration performed externally (by an accredited laboratory or a
qualified technician with a traceable reference). It does not calibrate sensors, and it does not
adjust stored measurements based on calibration results.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, NotFoundError
from app.core.timeutil import utcnow
from app.models.calibration import CalibrationRecord
from app.models.device import Device
from app.models.enums import AdminState, CalibrationStatus, DeviceType
from app.services import audit, system_settings
from app.services.audit import Actor
from app.services.calibration_status import compute_status, latest_records
from app.services.devices import get_device

EDITABLE = ("calibrated_on", "due_on", "provider", "certificate_reference", "result", "accuracy",
            "measurement_results", "notes")


def _validate(values: dict[str, Any]) -> None:
    today = utcnow().date()
    calibrated_on, due_on = values["calibrated_on"], values["due_on"]
    if calibrated_on > today:
        raise BusinessRuleError("calibration date cannot be in the future")
    if due_on <= calibrated_on:
        raise BusinessRuleError("next due date must be after the calibration date")
    if (due_on - calibrated_on).days > 5 * 366:
        raise BusinessRuleError("calibration interval longer than 5 years is not accepted")
    for point in values.get("measurement_results") or []:
        if not {"reference", "measured"} <= set(point):
            raise BusinessRuleError("each measurement result needs 'reference' and 'measured' values")


def _normalise_points(points: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if not points:
        return None
    out = []
    for p in points:
        reference, measured = float(p["reference"]), float(p["measured"])
        out.append({"reference": reference, "measured": measured, "error": round(measured - reference, 4),
                    "unit": p.get("unit") or "°C"})
    return out


def create_record(db: Session, actor: Actor, device_id: int, data: dict[str, Any]) -> CalibrationRecord:
    device = get_device(db, device_id)
    if device.device_type == DeviceType.GATEWAY:
        raise BusinessRuleError("gateways do not measure and are not calibrated")
    _validate(data)
    record = CalibrationRecord(device_id=device.id, created_by_id=actor.user_id, **{
        **{k: data.get(k) for k in EDITABLE},
        "provider": data["provider"].strip(), "certificate_reference": data["certificate_reference"].strip(),
        "measurement_results": _normalise_points(data.get("measurement_results")),
    })
    db.add(record)
    db.flush()
    audit.record(db, actor, "calibration.recorded", "device", device.id, entity_label=device.device_uid,
                 new={"calibration_record_id": record.id, **audit.snapshot(record, EDITABLE)})
    db.commit()
    return record


def update_record(db: Session, actor: Actor, record_id: int, changes: dict[str, Any], reason: str
                  ) -> CalibrationRecord:
    """Correct a documentation error. The previous values remain in the audit trail."""
    record = db.get(CalibrationRecord, record_id)
    if record is None:
        raise NotFoundError("calibration record not found")
    before = audit.snapshot(record, EDITABLE)
    merged = {**before, **{k: v for k, v in changes.items() if k in EDITABLE}}
    merged["calibrated_on"] = date.fromisoformat(str(merged["calibrated_on"]))
    merged["due_on"] = date.fromisoformat(str(merged["due_on"]))
    _validate(merged)
    for key, value in changes.items():
        if key == "measurement_results":
            value = _normalise_points(value)
        setattr(record, key, value)
    record.updated_by_id = actor.user_id
    previous, new = audit.changed_fields(before, audit.snapshot(record, EDITABLE))
    if not new:
        raise BusinessRuleError("no changes")
    device = db.get(Device, record.device_id)
    audit.record(db, actor, "calibration.corrected", "device", record.device_id,
                 entity_label=device.device_uid if device else None,
                 previous={"calibration_record_id": record.id, **previous},
                 new={"calibration_record_id": record.id, **new}, reason=reason)
    db.commit()
    return record


def records_for_device(db: Session, device_id: int) -> list[CalibrationRecord]:
    get_device(db, device_id)
    return list(db.execute(select(CalibrationRecord).where(CalibrationRecord.device_id == device_id)
                           .order_by(CalibrationRecord.calibrated_on.desc(), CalibrationRecord.id.desc())).scalars())


@dataclass
class CalibrationOverviewRow:
    device: Device
    status: CalibrationStatus
    latest: CalibrationRecord | None
    days_until_due: int | None


def overview(db: Session, status: CalibrationStatus | None = None) -> list[CalibrationOverviewRow]:
    devices = list(db.execute(select(Device).where(Device.device_type != DeviceType.GATEWAY,
                                                   Device.admin_state != AdminState.DISABLED)
                              .order_by(Device.device_uid)).unique().scalars())
    latest = latest_records(db, [d.id for d in devices]) if devices else {}
    due_soon_days = system_settings.get(db, "calibration_due_soon_days")
    today = utcnow().date()
    rows = []
    for d in devices:
        record = latest.get(d.id)
        s = compute_status(record.due_on if record else None, today, due_soon_days)
        if status is None or s == status:
            rows.append(CalibrationOverviewRow(d, s, record, (record.due_on - today).days if record else None))
    order = {CalibrationStatus.OVERDUE: 0, CalibrationStatus.DUE_SOON: 1, CalibrationStatus.NOT_CALIBRATED: 2,
             CalibrationStatus.VALID: 3}
    return sorted(rows, key=lambda r: (order[r.status], r.days_until_due if r.days_until_due is not None else 0))
