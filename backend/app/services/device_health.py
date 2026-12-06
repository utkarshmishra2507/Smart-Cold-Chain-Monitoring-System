"""Derive the operator-facing device status from real connectivity and health data.

A device is never shown as online merely because it is registered: ``connectivity`` starts as
``unknown`` and only the telemetry pipeline / connectivity monitor change it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.models.device import Device, DeviceStatus
from app.models.enums import AdminState, CalibrationStatus, Connectivity, DeviceDisplayStatus, DeviceType
from app.services.calibration_status import compute_status


@dataclass
class DeviceHealth:
    display_status: DeviceDisplayStatus
    warnings: list[str] = field(default_factory=list)
    calibration_status: CalibrationStatus = CalibrationStatus.NOT_CALIBRATED
    calibration_due_on: date | None = None


def heartbeat_timeout_seconds(device: Device, missed_intervals: int) -> int:
    if device.heartbeat_timeout_seconds:
        return device.heartbeat_timeout_seconds
    return max(device.measurement_interval_seconds * missed_intervals, 30)


def evaluate(
    device: Device,
    status: DeviceStatus | None,
    calibration_due_on: date | None,
    settings_values: dict[str, Any],
    today: date,
) -> DeviceHealth:
    calibration = compute_status(calibration_due_on, today, settings_values["calibration_due_soon_days"])
    warnings: list[str] = []
    if device.device_type != DeviceType.GATEWAY:
        if calibration == CalibrationStatus.OVERDUE:
            warnings.append("Calibration overdue")
        elif calibration == CalibrationStatus.NOT_CALIBRATED:
            warnings.append("No calibration record")
    if status is not None:
        if status.battery_percentage is not None and status.battery_percentage < settings_values[
            "low_battery_threshold_pct"
        ]:
            warnings.append(f"Low battery ({status.battery_percentage}%)")
        if status.signal_strength_dbm is not None and status.signal_strength_dbm < settings_values[
            "weak_signal_threshold_dbm"
        ]:
            warnings.append(f"Weak signal ({status.signal_strength_dbm} dBm)")
        if status.door_open:
            warnings.append("Door open")

    if device.admin_state == AdminState.DISABLED:
        display = DeviceDisplayStatus.DISABLED
    elif device.admin_state == AdminState.MAINTENANCE:
        display = DeviceDisplayStatus.MAINTENANCE
    elif status is None or status.connectivity != Connectivity.ONLINE:
        display = DeviceDisplayStatus.OFFLINE
        if status is None or status.connectivity == Connectivity.UNKNOWN:
            warnings.insert(0, "Never connected")
    else:
        # "No calibration record" alone is informational and does not turn a device amber.
        actionable = [w for w in warnings if w != "No calibration record"]
        display = DeviceDisplayStatus.WARNING if actionable else DeviceDisplayStatus.ONLINE
    return DeviceHealth(display, warnings, calibration, calibration_due_on)
