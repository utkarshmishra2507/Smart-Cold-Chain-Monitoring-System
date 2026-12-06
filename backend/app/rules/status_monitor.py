"""Connectivity monitor: marks devices offline after their heartbeat timeout and raises alerts.

Liveness uses *server receive time* (``last_seen_at``) so device clock errors cannot hide an
outage. A Last-Will message marks a device offline immediately, but the offline alert is only
raised once the heartbeat timeout has elapsed, which suppresses alerts for brief network blips.
Devices that have never communicated show "Never connected" and do not raise alerts.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models.device import Device, DeviceEvent
from app.models.enums import AdminState, AlertCategory, AlertSeverity, Connectivity, DeviceType
from app.services import alerts, system_settings
from app.services.device_health import heartbeat_timeout_seconds


def run_connectivity_check(db: Session, now: datetime | None = None) -> dict[str, int]:
    now = now or utcnow()
    settings_values = system_settings.get_all(db)
    devices = list(db.execute(select(Device)).unique().scalars())
    by_id = {d.id: d for d in devices}
    went_offline = raised = 0
    for device in devices:
        status = device.status
        category = AlertCategory.GATEWAY_OFFLINE if device.device_type == DeviceType.GATEWAY \
            else AlertCategory.SENSOR_OFFLINE
        key = alerts.device_dedup_key(device.id, category)
        if device.admin_state == AdminState.DISABLED:
            alerts.clear_condition(db, key, now)
            continue
        if status is None or status.last_seen_at is None:
            continue
        timeout = heartbeat_timeout_seconds(device, settings_values["offline_missed_intervals"])
        silent_for = (now - status.last_seen_at).total_seconds()
        if silent_for <= timeout:
            continue
        if status.connectivity == Connectivity.ONLINE:
            status.connectivity = Connectivity.OFFLINE
            status.connectivity_changed_at = now
            went_offline += 1
            db.add(DeviceEvent(device_id=device.id, device_uid=device.device_uid, event_type="offline",
                               severity="warning", occurred_at=now,
                               message=f"No communication for {int(silent_for)} s (timeout {timeout} s)",
                               details={"last_seen_at": status.last_seen_at.isoformat(), "timeout_seconds": timeout}))
        if device.admin_state != AdminState.ACTIVE:
            continue  # maintenance: track connectivity but do not alert
        kind = "Gateway" if device.device_type == DeviceType.GATEWAY else "Sensor"
        description = (f"No valid communication from {device.device_uid} since "
                       f"{status.last_seen_at:%Y-%m-%d %H:%M:%S} UTC (timeout {timeout} s). "
                       "Conditions at this location are currently not being monitored.")
        gateway = by_id.get(device.gateway_id) if device.gateway_id else None
        if gateway is not None and gateway.status and gateway.status.connectivity != Connectivity.ONLINE:
            description += f" Its gateway {gateway.device_uid} is also offline."
        _, created = alerts.raise_alert(
            db, device=device, category=category, severity=AlertSeverity.CRITICAL,
            title=f"{kind} offline: {device.device_uid}", description=description,
            measured_value=round(silent_for), threshold_value=timeout, unit="s", detected_at=now,
        )
        raised += int(created)
    db.commit()
    return {"went_offline": went_offline, "alerts_raised": raised}
