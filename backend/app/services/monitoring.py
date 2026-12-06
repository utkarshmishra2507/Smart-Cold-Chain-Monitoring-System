"""Live overview for dashboards: per-area and per-device colour status plus summary counts.

Colours: green = monitored and within limits; amber = needs attention (out of range but not yet
an excursion, recovering, device warning); red = active excursion; grey = not being monitored
(offline, never connected, maintenance, disabled, no device or no profile).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models.alert import Alert
from app.models.device import Device, DeviceRuleState
from app.models.enums import (
    AlertSeverity,
    AlertStatus,
    CalibrationStatus,
    ConditionStatus,
    DeviceDisplayStatus,
    DeviceType,
    ExcursionStatus,
    Metric,
    ReadingStatus,
    RuleStateName,
)
from app.models.excursion import Excursion
from app.models.organization import Facility, MonitoredArea, Site
from app.rules.thresholds import classify, limits_for
from app.services import profiles
from app.services.devices import DeviceView, build_views

SEVERITY_ORDER = {"red": 3, "amber": 2, "grey": 1, "green": 0}


@dataclass
class DeviceTile:
    view: DeviceView
    color: str
    reasons: list[str]
    temperature_status: str | None
    humidity_status: str | None
    active_excursion: Excursion | None
    pending_metrics: list[str]


@dataclass
class AreaTile:
    area: MonitoredArea
    color: str
    reasons: list[str]
    profile: dict[str, Any] | None
    devices: list[DeviceTile] = field(default_factory=list)
    active_alerts: int = 0


def _device_tile(db: Session, view: DeviceView, version: Any, active: dict[int, Excursion],
                 states: dict[int, list[DeviceRuleState]], alerting: set[int]) -> DeviceTile:
    d, status = view.device, view.device.status
    reasons: list[str] = []
    t_status = h_status = None
    if version is not None and status is not None:
        tl, hl = limits_for(version, Metric.TEMPERATURE), limits_for(version, Metric.HUMIDITY)
        if status.last_temperature_c is not None and tl:
            t_status = classify(status.last_temperature_c, tl).value
        if status.last_humidity_rh is not None and hl:
            h_status = classify(status.last_humidity_rh, hl).value
    pending = [s.metric.value for s in states.get(d.id, [])
               if s.state in (RuleStateName.PENDING, RuleStateName.RECOVERING)]
    excursion = active.get(d.id)
    display = view.health.display_status
    if display in (DeviceDisplayStatus.DISABLED, DeviceDisplayStatus.MAINTENANCE, DeviceDisplayStatus.OFFLINE):
        color = "grey"
        reasons.append({DeviceDisplayStatus.DISABLED: "Disabled", DeviceDisplayStatus.MAINTENANCE: "Maintenance",
                        DeviceDisplayStatus.OFFLINE: "Offline — not monitored"}[display])
        if excursion is not None:
            reasons.append(f"Active excursion {excursion.code} (last known)")
    elif excursion is not None:
        color = "red"
        reasons.append(f"Active {excursion.metric.value} excursion {excursion.code}")
    else:
        color = "green"
        out = [m for m, s in (("temperature", t_status), ("humidity", h_status))
               if s in (ReadingStatus.HIGH.value, ReadingStatus.LOW.value)]
        if out:
            reasons.append("Out of range (within persistence delay): " + ", ".join(out))
        if pending and not out:
            reasons.append("Recovering: " + ", ".join(pending))
        if display == DeviceDisplayStatus.WARNING:
            reasons += [w for w in view.health.warnings if w != "No calibration record"]
        if d.id in alerting:
            reasons.append("Unacknowledged warning alert")
        if reasons:
            color = "amber"
    return DeviceTile(view, color, reasons, t_status, h_status, excursion, pending)


def overview(db: Session, site_id: int | None = None) -> tuple[list[AreaTile], list[DeviceTile]]:
    now = utcnow()
    devices = list(db.execute(select(Device).where(Device.device_type != DeviceType.GATEWAY)
                              .order_by(Device.device_uid)).unique().scalars())
    views = {v.device.id: v for v in build_views(db, devices)}
    active = {e.device_id: e for e in db.execute(select(Excursion).where(
        Excursion.condition_status == ConditionStatus.ACTIVE)).unique().scalars()}
    states: dict[int, list[DeviceRuleState]] = {}
    for s in db.execute(select(DeviceRuleState)).scalars():
        states.setdefault(s.device_id, []).append(s)
    alerting = set(db.execute(select(Alert.device_id).where(
        Alert.status == AlertStatus.OPEN, Alert.is_active, Alert.severity == AlertSeverity.WARNING)).scalars())
    alert_counts = dict(db.execute(select(Alert.area_id, func.count()).where(
        Alert.status != AlertStatus.RESOLVED, Alert.is_active).group_by(Alert.area_id)).all())

    area_stmt = select(MonitoredArea).join(Facility).join(Site).where(MonitoredArea.is_active.is_(True))
    if site_id:
        area_stmt = area_stmt.where(Facility.site_id == site_id)
    areas = list(db.execute(area_stmt.order_by(Site.code, Facility.code, MonitoredArea.code)).unique().scalars())
    tiles: list[AreaTile] = []
    for area in areas:
        version = profiles.version_for_area(db, area.id, now)
        profile = None
        if version is not None:
            profile = {"name": version.profile.name, "version": version.version, "temp_min_c": version.temp_min_c,
                       "temp_max_c": version.temp_max_c, "humidity_min_rh": version.humidity_min_rh,
                       "humidity_max_rh": version.humidity_max_rh,
                       "excursion_delay_seconds": version.excursion_delay_seconds}
        area_devices = [views[d.id] for d in devices if d.area_id == area.id]
        dtiles = [_device_tile(db, v, version, active, states, alerting) for v in area_devices]
        tile = AreaTile(area, "green", [], profile, dtiles, int(alert_counts.get(area.id, 0)))
        colors = [t.color for t in dtiles]
        if not dtiles:
            tile.color, tile.reasons = "grey", ["No sensor assigned"]
        elif profile is None:
            tile.color, tile.reasons = "grey", ["No monitoring profile assigned — readings are not evaluated"]
        elif "red" in colors:
            tile.color = "red"
        elif "amber" in colors or ("grey" in colors and "green" in colors):
            tile.color = "amber"
            if "grey" in colors:
                tile.reasons.append("Some sensors are not reporting")
        elif all(c == "grey" for c in colors):
            tile.color = "grey"
        for t in dtiles:
            tile.reasons += [f"{t.view.device.device_uid}: {r}" for r in t.reasons]
        tiles.append(tile)
    unassigned = [_device_tile(db, views[d.id], None, active, states, alerting) for d in devices
                  if d.area_id is None and not site_id]
    return tiles, unassigned


def summary(db: Session) -> dict[str, Any]:
    devices = list(db.execute(select(Device)).unique().scalars())
    views = build_views(db, devices)
    by_status: dict[str, int] = {s.value: 0 for s in DeviceDisplayStatus}
    never = 0
    for v in views:
        by_status[v.health.display_status.value] += 1
        never += int("Never connected" in v.health.warnings)
    sensors = [v for v in views if v.device.device_type != DeviceType.GATEWAY]
    calibration = {s.value: 0 for s in CalibrationStatus}
    for v in sensors:
        if v.health.display_status != DeviceDisplayStatus.DISABLED:
            calibration[v.health.calibration_status.value] += 1

    def count(model: Any, *conditions: Any) -> int:
        return db.execute(select(func.count()).select_from(model).where(*conditions)).scalar_one()

    unresolved = Alert.status != AlertStatus.RESOLVED
    tiles, _ = overview(db)
    area_colors = {c: 0 for c in SEVERITY_ORDER}
    for t in tiles:
        area_colors[t.color] += 1
    return {
        "generated_at": utcnow(),
        "devices": {"total": len(views), **by_status, "never_connected": never,
                    "simulated": sum(1 for v in views if v.device.is_simulated)},
        "alerts": {
            "active_critical": count(Alert, unresolved, Alert.is_active, Alert.severity == AlertSeverity.CRITICAL),
            "active_warning": count(Alert, unresolved, Alert.is_active, Alert.severity == AlertSeverity.WARNING),
            "unacknowledged": count(Alert, Alert.status == AlertStatus.OPEN),
        },
        "excursions": {
            "active": count(Excursion, Excursion.condition_status == ConditionStatus.ACTIVE),
            "open_investigations": count(Excursion, Excursion.status != ExcursionStatus.CLOSED),
            "awaiting_quality_review": count(Excursion, Excursion.status == ExcursionStatus.RESOLVED),
        },
        "calibration": calibration,
        "areas": {"total": len(tiles), **area_colors},
    }
