"""Device condition checks: battery, door, calibration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models.device import Device, DeviceStatus
from app.models.enums import AdminState, AlertCategory, AlertSeverity, CalibrationStatus, DeviceType
from app.models.profile import MonitoringProfileVersion
from app.services import alerts, system_settings
from app.services.calibration_status import compute_status, latest_records

BATTERY_HYSTERESIS_PCT = 5


def check_battery(db: Session, device: Device, battery: int | None, settings_values: dict[str, Any]) -> None:
    if battery is None or device.admin_state != AdminState.ACTIVE:
        return
    threshold = settings_values["low_battery_threshold_pct"]
    key = alerts.device_dedup_key(device.id, AlertCategory.LOW_BATTERY)
    if battery < threshold:
        alerts.raise_alert(
            db, device=device, category=AlertCategory.LOW_BATTERY, severity=AlertSeverity.WARNING,
            title=f"Low battery on {device.device_uid}",
            description=f"Battery at {battery}% (threshold {threshold}%). Replace or recharge to avoid data loss.",
            measured_value=battery, threshold_value=threshold, unit="%",
        )
    elif battery >= threshold + BATTERY_HYSTERESIS_PCT:
        alerts.clear_condition(db, key)


def update_door(
    db: Session, device: Device, status: DeviceStatus, door_open: bool | None, at: datetime,
    version: MonitoringProfileVersion | None,
) -> None:
    if door_open is None:
        return
    key = alerts.device_dedup_key(device.id, AlertCategory.DOOR_OPEN)
    if not door_open:
        status.door_open = False
        status.door_open_since = None
        alerts.clear_condition(db, key, at)
        return
    if not status.door_open or status.door_open_since is None:
        status.door_open_since = at
    status.door_open = True
    limit = version.door_open_alert_seconds if version else None
    if limit and device.admin_state == AdminState.ACTIVE and (at - status.door_open_since).total_seconds() >= limit:
        where = device.area.code if device.area else device.device_uid
        alerts.raise_alert(
            db, device=device, category=AlertCategory.DOOR_OPEN, severity=AlertSeverity.WARNING,
            title=f"Door open too long at {where}",
            description=f"Door contact reported open since {status.door_open_since:%Y-%m-%d %H:%M:%S} UTC "
                        f"(limit {limit} s).",
            measured_value=(at - status.door_open_since).total_seconds(), threshold_value=limit, unit="s",
        )


def run_calibration_checks(db: Session) -> int:
    """Raise calibration-due (info) / overdue (warning) alerts and clear them when resolved."""
    settings_values = system_settings.get_all(db)
    devices = list(db.execute(select(Device).where(Device.admin_state != AdminState.DISABLED,
                                                   Device.device_type != DeviceType.GATEWAY)).unique().scalars())
    records = latest_records(db, [d.id for d in devices]) if devices else {}
    today = utcnow().date()
    raised = 0
    for device in devices:
        record = records.get(device.id)
        status = compute_status(record.due_on if record else None, today, settings_values["calibration_due_soon_days"])
        due_key = alerts.device_dedup_key(device.id, AlertCategory.CALIBRATION_DUE)
        overdue_key = alerts.device_dedup_key(device.id, AlertCategory.CALIBRATION_OVERDUE)
        if status == CalibrationStatus.OVERDUE and record:
            alerts.clear_condition(db, due_key)
            _, created = alerts.raise_alert(
                db, device=device, category=AlertCategory.CALIBRATION_OVERDUE, severity=AlertSeverity.WARNING,
                title=f"Calibration overdue for {device.device_uid}",
                description=f"Calibration was due on {record.due_on.isoformat()} (certificate "
                            f"{record.certificate_reference}). Measurements may not be traceable.",
            )
            raised += int(created)
        elif status == CalibrationStatus.DUE_SOON and record:
            alerts.clear_condition(db, overdue_key)
            _, created = alerts.raise_alert(
                db, device=device, category=AlertCategory.CALIBRATION_DUE, severity=AlertSeverity.INFO,
                title=f"Calibration due soon for {device.device_uid}",
                description=f"Calibration is due on {record.due_on.isoformat()} "
                            f"({(record.due_on - today).days} days).",
            )
            raised += int(created)
        else:
            alerts.clear_condition(db, due_key)
            alerts.clear_condition(db, overdue_key)
    db.commit()
    return raised
