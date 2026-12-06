"""Runtime settings stored in the database, with typed validation and audit."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError
from app.core.timeutil import is_valid_timezone
from app.models.settings import SystemSetting
from app.services import audit
from app.services.audit import Actor


@dataclass(frozen=True)
class SettingDef:
    kind: type
    default: Any
    description: str
    minimum: float | None = None
    maximum: float | None = None
    timezone: bool = False


SETTING_DEFINITIONS: dict[str, SettingDef] = {
    "low_battery_threshold_pct": SettingDef(int, 20, "Battery level (%) below which a low-battery alert is raised", 1, 99),
    "calibration_due_soon_days": SettingDef(int, 30, "Days before the due date when calibration is 'due soon'", 1, 365),
    "alert_escalation_minutes": SettingDef(
        int, 15, "Minutes a critical alert may stay unacknowledged before escalation", 1, 1440
    ),
    "offline_missed_intervals": SettingDef(
        int, 3, "Missed measurement intervals before a device is considered offline", 2, 50
    ),
    "late_reading_threshold_seconds": SettingDef(
        int, 120, "A reading received more than this long after it was recorded is 'late'", 10, 86400
    ),
    "missing_readings_alert_threshold": SettingDef(
        int, 3, "Consecutive missing sequence numbers that raise a missing-readings alert", 1, 10000
    ),
    "weak_signal_threshold_dbm": SettingDef(int, -95, "Signal strength (dBm) below which a device shows a warning", -150, 0),
    "retrospective_settle_seconds": SettingDef(
        int, 30, "Quiet period after back-filled data before retrospective analysis runs", 5, 3600
    ),
    "report_timezone": SettingDef(str, "UTC", "Default timezone used in generated reports", timezone=True),
    "email_notifications_enabled": SettingDef(bool, True, "Send email notifications when SMTP is configured"),
}

_CACHE_TTL_SECONDS = 15.0
_cache: tuple[float, dict[str, Any]] | None = None


def _coerce(key: str, value: Any) -> Any:
    definition = SETTING_DEFINITIONS.get(key)
    if definition is None:
        raise BusinessRuleError(f"unknown setting '{key}'")
    if definition.kind is bool:
        if not isinstance(value, bool):
            raise BusinessRuleError(f"{key} must be true or false")
        return value
    if definition.kind is int:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
            raise BusinessRuleError(f"{key} must be an integer")
        value = int(value)
        if definition.minimum is not None and value < definition.minimum:
            raise BusinessRuleError(f"{key} must be ≥ {definition.minimum:g}")
        if definition.maximum is not None and value > definition.maximum:
            raise BusinessRuleError(f"{key} must be ≤ {definition.maximum:g}")
        return value
    if not isinstance(value, str) or not value.strip():
        raise BusinessRuleError(f"{key} must be a non-empty string")
    if definition.timezone and not is_valid_timezone(value):
        raise BusinessRuleError(f"{key}: unknown timezone '{value}'")
    return value.strip()


def get_all(db: Session, *, use_cache: bool = False) -> dict[str, Any]:
    global _cache
    if use_cache and _cache and time.monotonic() - _cache[0] < _CACHE_TTL_SECONDS:
        return dict(_cache[1])
    values = {k: d.default for k, d in SETTING_DEFINITIONS.items()}
    for row in db.execute(select(SystemSetting)).scalars():
        if row.key in values:
            values[row.key] = row.value
    _cache = (time.monotonic(), values)
    return dict(values)


def get(db: Session, key: str, *, use_cache: bool = True) -> Any:
    return get_all(db, use_cache=use_cache)[key]


def invalidate_cache() -> None:
    global _cache
    _cache = None


def update(db: Session, actor: Actor, changes: dict[str, Any], reason: str) -> dict[str, Any]:
    if not reason or not reason.strip():
        raise BusinessRuleError("a reason is required to change system settings")
    current = get_all(db)
    coerced = {k: _coerce(k, v) for k, v in changes.items()}
    previous, new = {}, {}
    for key, value in coerced.items():
        if current[key] == value:
            continue
        row = db.get(SystemSetting, key)
        if row is None:
            db.add(SystemSetting(key=key, value=value, updated_by_id=actor.user_id))
        else:
            row.value = value
            row.updated_by_id = actor.user_id
        previous[key], new[key] = current[key], value
    if new:
        audit.record(db, actor, "settings.updated", "system_settings", None, previous=previous, new=new, reason=reason)
    db.commit()
    invalidate_cache()
    return get_all(db)
