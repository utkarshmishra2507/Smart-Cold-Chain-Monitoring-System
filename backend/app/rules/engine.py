"""Real-time rules engine: applies the excursion state machine to stored, timely readings."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models.device import Device, DeviceRuleState, DeviceStatus
from app.models.enums import (
    AdminState,
    AlertCategory,
    AlertSeverity,
    Direction,
    Metric,
    RuleStateName,
)
from app.models.excursion import Excursion
from app.models.profile import MonitoringProfileVersion
from app.models.telemetry import SensorReading
from app.rules.device_conditions import check_battery, update_door
from app.rules.thresholds import Limits, RuleState, limit_value, limits_for, step
from app.services import alerts, excursions

UNITS = {Metric.TEMPERATURE: "°C", Metric.HUMIDITY: "%RH"}
CATEGORIES = {
    (Metric.TEMPERATURE, Direction.HIGH): AlertCategory.TEMPERATURE_HIGH,
    (Metric.TEMPERATURE, Direction.LOW): AlertCategory.TEMPERATURE_LOW,
    (Metric.HUMIDITY, Direction.HIGH): AlertCategory.HUMIDITY_HIGH,
    (Metric.HUMIDITY, Direction.LOW): AlertCategory.HUMIDITY_LOW,
}
# Temperature excursions are critical; humidity excursions are warnings (configurable in code).
SEVERITIES = {Metric.TEMPERATURE: AlertSeverity.CRITICAL, Metric.HUMIDITY: AlertSeverity.WARNING}


def excursion_dedup_key(excursion_id: int) -> str:
    return f"excursion:{excursion_id}"


def state_row(db: Session, device_id: int, metric: Metric) -> DeviceRuleState:
    row = db.get(DeviceRuleState, (device_id, metric))
    if row is None:
        row = DeviceRuleState(device_id=device_id, metric=metric, state=RuleStateName.NORMAL)
        db.add(row)
        db.flush()
    return row


def gap_reset_seconds(device: Device, version: MonitoringProfileVersion) -> float:
    return float(max(3 * device.measurement_interval_seconds, 3 * version.measurement_interval_seconds, 300))


def raise_excursion_alert(
    db: Session, device: Device, excursion: Excursion, value: float, limits: Limits, delay_seconds: int,
    retrospective: bool = False, ongoing: bool = True,
) -> None:
    """Alert for an excursion. Retrospective + already ended → warning ("review required");
    retrospective but still ongoing → normal severity (product is out of range right now)."""
    metric, direction = excursion.metric, excursion.direction
    unit = UNITS[metric]
    where = device.area.code if device.area else device.device_uid
    word = "above the maximum" if direction == Direction.HIGH else "below the minimum"
    prefix = ("Delayed detection: " if ongoing else "Retrospective: ") if retrospective else ""
    title = f"{prefix}{direction.value.capitalize()} {metric.value} excursion at {where}"
    description = (
        f"{device.device_uid} recorded {metric.value} {word} limit of {limit_value(limits, direction):g} {unit} "
        f"continuously for at least {delay_seconds} s (started {excursion.started_at:%Y-%m-%d %H:%M:%S} UTC; "
        f"latest value {value:g} {unit})."
    )
    if retrospective:
        description += " Detected in buffered data received late; review required."
    alerts.raise_alert(
        db, device=device, category=CATEGORIES[(metric, direction)],
        severity=AlertSeverity.WARNING if retrospective and not ongoing else SEVERITIES[metric],
        title=title, description=description, measured_value=value,
        threshold_value=limit_value(limits, direction), unit=unit, excursion=excursion,
        dedup_key=excursion_dedup_key(excursion.id), detected_at=excursion.detected_at,
    )


def evaluate_reading(
    db: Session,
    device: Device,
    status: DeviceStatus,
    reading: SensorReading,
    version: MonitoringProfileVersion | None,
    settings_values: dict[str, Any],
    now: datetime | None = None,
) -> None:
    """Evaluate an in-order, timely reading. Late/out-of-order data never reaches this function."""
    now = now or utcnow()
    if version is not None:
        allow_new = device.admin_state == AdminState.ACTIVE
        for metric, value in ((Metric.TEMPERATURE, reading.temperature_c), (Metric.HUMIDITY, reading.humidity_rh)):
            limits = limits_for(version, metric)
            if value is None or limits is None:
                continue
            row = state_row(db, device.id, metric)
            current = RuleState(row.state, row.direction, row.violation_started_at, row.recovery_started_at,
                                row.last_evaluated_at)
            result = step(current, value, reading.recorded_at, limits,
                          excursion_delay_seconds=version.excursion_delay_seconds,
                          recovery_delay_seconds=version.recovery_delay_seconds,
                          allow_new_excursion=allow_new, gap_reset_seconds=gap_reset_seconds(device, version))
            for event in result.events:
                if event.kind == "excursion_ended":
                    _end_excursion(db, row, event.at)
                elif event.kind == "excursion_started":
                    excursion = excursions.open_excursion(
                        db, device=device, metric=metric, direction=event.direction, started_at=event.at,
                        detected_at=now, version=version, limit_value=limit_value(limits, event.direction),
                        current_value=value)
                    row.excursion_id = excursion.id
                    raise_excursion_alert(db, device, excursion, value, limits, version.excursion_delay_seconds)
            new = result.state
            if new.state in (RuleStateName.EXCURSION, RuleStateName.RECOVERING) and row.excursion_id:
                active = db.get(Excursion, row.excursion_id)
                if active is not None:
                    excursions.refresh_stats(db, active, until=reading.recorded_at)
            row.state, row.direction = new.state, new.direction
            row.violation_started_at, row.recovery_started_at = new.violation_started_at, new.recovery_started_at
            row.last_evaluated_at = new.last_evaluated_at
            row.last_value = value
    update_door(db, device, status, reading.door_open, reading.recorded_at, version)
    check_battery(db, device, reading.battery_percentage, settings_values)


def _end_excursion(db: Session, row: DeviceRuleState, ended_at: datetime) -> None:
    if row.excursion_id is None:
        return
    excursion = db.get(Excursion, row.excursion_id)
    if excursion is not None:
        excursions.mark_recovered(db, excursion, ended_at)
        alerts.clear_condition(db, excursion_dedup_key(excursion.id), ended_at)
    row.excursion_id = None
