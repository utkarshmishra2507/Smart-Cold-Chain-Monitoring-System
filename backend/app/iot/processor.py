"""Telemetry processing pipeline (transport-independent).

    MQTT message ─► parse topic ─► decode JSON ─► authorise publisher ─► validate each reading
    ─► idempotent insert ─► classify timeliness ─► update device status ─► rules engine

One MQTT message is processed in one database transaction. Validation failures are recorded
as device communication events and committed (the message is then acknowledged — it would
never become valid by redelivery). Database errors propagate so the consumer does *not*
acknowledge the message and the broker redelivers it later.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.timeutil import utcnow
from app.iot.telemetry_schema import StatusMessage, TelemetryReading
from app.models.device import Device, DeviceEvent, DeviceStatus
from app.models.enums import (
    AdminState,
    AlertCategory,
    AlertSeverity,
    Connectivity,
    DeviceType,
    Metric,
    ReadingStatus,
)
from app.models.telemetry import SensorReading
from app.rules import engine
from app.rules.device_conditions import check_battery
from app.rules.thresholds import classify, limits_for
from app.services import alerts, profiles, system_settings

log = logging.getLogger("app.iot.processor")
MAX_PAYLOAD_BYTES = 256 * 1024


@dataclass
class ProcessResult:
    accepted: int = 0
    duplicates: int = 0
    rejected: int = 0
    late: int = 0
    out_of_order: int = 0
    errors: list[str] = field(default_factory=list)


class TelemetryProcessor:
    def __init__(self, session_factory: sessionmaker[Session], settings: Settings | None = None,
                 clock: Callable[[], datetime] = utcnow) -> None:
        self.session_factory = session_factory
        self.settings = settings or get_settings()
        self.clock = clock

    # --- entry point ----------------------------------------------------------------------------
    def handle(self, topic: str, payload: bytes) -> ProcessResult:
        result = ProcessResult()
        parts = topic.split("/")
        if len(parts) != 3 or parts[0] != self.settings.mqtt_topic_prefix or parts[2] not in {"telemetry", "status"}:
            log.warning("ignored message on unexpected topic", extra={"topic": topic})
            result.rejected += 1
            result.errors.append("unexpected topic")
            return result
        publisher_uid, kind = parts[1], parts[2]
        with self.session_factory() as db:
            if len(payload) > MAX_PAYLOAD_BYTES:
                self._reject(db, None, publisher_uid, "payload too large", {"bytes": len(payload)}, result)
            else:
                try:
                    data = json.loads(payload)
                except (ValueError, UnicodeDecodeError):
                    self._reject(db, None, publisher_uid, "invalid JSON", None, result)
                    data = None
                if data is not None:
                    publisher = self._device_by_uid(db, publisher_uid)
                    if publisher is None:
                        self._reject(db, None, publisher_uid, "unknown device (not registered)", None, result)
                    elif kind == "telemetry":
                        self._handle_telemetry(db, publisher, data, result)
                    else:
                        self._handle_status(db, publisher, data, result)
            db.commit()
        return result

    # --- telemetry -------------------------------------------------------------------------------
    def _handle_telemetry(self, db: Session, publisher: Device, data: Any, result: ProcessResult) -> None:
        if isinstance(data, dict) and "readings" in data:
            items = data["readings"]
            if not isinstance(items, list) or not items:
                self._reject(db, publisher, publisher.device_uid, "batch 'readings' must be a non-empty list",
                             None, result)
                return
            if len(items) > self.settings.max_batch_size:
                self._reject(db, publisher, publisher.device_uid,
                             f"batch larger than {self.settings.max_batch_size} readings", {"size": len(items)}, result)
                return
        elif isinstance(data, dict):
            items = [data]
        else:
            self._reject(db, publisher, publisher.device_uid, "payload must be a JSON object", None, result)
            return

        valid: list[TelemetryReading] = []
        for item in items:
            try:
                valid.append(TelemetryReading.model_validate(item))
            except ValidationError as exc:
                errors = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:5]]
                device_uid = item.get("device_id") if isinstance(item, dict) else None
                self._reject(db, publisher, str(device_uid or publisher.device_uid), "validation failed",
                             {"errors": errors}, result)
        # Process in recorded order per device so buffered batches are classified correctly.
        valid.sort(key=lambda r: (r.device_id, r.recorded_at, r.sequence))
        settings_values = system_settings.get_all(db, use_cache=True)
        for reading in valid:
            self._process_reading(db, publisher, reading, settings_values, result)

    def _process_reading(self, db: Session, publisher: Device, msg: TelemetryReading,
                         settings_values: dict[str, Any], result: ProcessResult) -> None:
        now = self.clock()
        device = publisher if msg.device_id == publisher.device_uid else self._device_by_uid(db, msg.device_id)
        if device is None:
            self._reject(db, publisher, msg.device_id, "unknown device (not registered)", None, result)
            return
        if device.id != publisher.id and not (
            publisher.device_type == DeviceType.GATEWAY and device.gateway_id == publisher.id
        ):
            self._reject(db, device, msg.device_id, "publisher not authorised for this device",
                         {"publisher": publisher.device_uid}, result, severity="warning")
            return
        if device.admin_state == AdminState.DISABLED:
            self._reject(db, device, msg.device_id, "device is disabled", None, result)
            return
        recorded_at = msg.recorded_at
        if recorded_at > now + timedelta(seconds=self.settings.max_future_skew_seconds):
            self._reject(db, device, msg.device_id, "timestamp is in the future (check device clock)",
                         {"recorded_at": recorded_at.isoformat(), "received_at": now.isoformat()}, result)
            return
        if recorded_at < now - timedelta(days=self.settings.max_reading_age_days):
            self._reject(db, device, msg.device_id, "timestamp older than the accepted window",
                         {"recorded_at": recorded_at.isoformat()}, result)
            return

        db.flush()  # earlier readings of this batch: persist before the locked (refreshing) read
        status = db.execute(select(DeviceStatus).where(DeviceStatus.device_id == device.id).with_for_update()
                            .execution_options(populate_existing=True)
                            ).scalar_one_or_none()
        if status is None:
            status = DeviceStatus(device_id=device.id)
            db.add(status)
            db.flush()
        out_of_order = status.last_reading_recorded_at is not None and recorded_at <= status.last_reading_recorded_at
        late = (now - recorded_at).total_seconds() > settings_values["late_reading_threshold_seconds"]

        version = profiles.version_for_area(db, device.area_id, recorded_at)
        temp_status = humidity_status = ReadingStatus.NOT_EVALUATED
        if version is not None:
            tl, hl = limits_for(version, Metric.TEMPERATURE), limits_for(version, Metric.HUMIDITY)
            if msg.temperature_c is not None and tl:
                temp_status = classify(msg.temperature_c, tl)
            if msg.humidity_rh is not None and hl:
                humidity_status = classify(msg.humidity_rh, hl)

        values = dict(
            recorded_at=recorded_at, received_at=now, device_id=device.id, area_id=device.area_id,
            via_gateway_id=publisher.id if publisher.id != device.id else None, sequence=msg.sequence,
            temperature_c=msg.temperature_c, humidity_rh=msg.humidity_rh,
            battery_percentage=_round(msg.battery_percentage), signal_strength_dbm=_round(msg.signal_strength),
            door_open=msg.door_open, is_simulated=device.is_simulated or msg.simulated, is_late=late,
            is_out_of_order=out_of_order, temperature_status=temp_status, humidity_status=humidity_status,
            profile_version_id=version.id if version else None,
        )
        inserted_id = db.execute(
            insert(SensorReading).values(**values)
            .on_conflict_do_nothing(constraint="uq_sensor_readings_identity").returning(SensorReading.id)
        ).scalar_one_or_none()
        if inserted_id is None:
            result.duplicates += 1
            self._mark_seen(db, device, status, now)
            return
        result.accepted += 1
        self._mark_seen(db, device, status, now)

        if out_of_order or late:
            result.late += int(late)
            result.out_of_order += int(out_of_order)
            # Never raise a live alarm from old data: queue the window for retrospective analysis.
            status.retro_window_start = min(filter(None, [status.retro_window_start, recorded_at]))
            status.retro_window_end = max(filter(None, [status.retro_window_end, recorded_at]))
            status.retro_last_received_at = now
            if not out_of_order:
                self._advance_current(db, device, status, msg, recorded_at, now, settings_values)
            return

        self._advance_current(db, device, status, msg, recorded_at, now, settings_values)
        reading = db.get(SensorReading, (inserted_id, recorded_at))
        assert reading is not None
        engine.evaluate_reading(db, device, status, reading, version, settings_values, now)

    def _advance_current(self, db: Session, device: Device, status: DeviceStatus, msg: TelemetryReading,
                         recorded_at: datetime, now: datetime, settings_values: dict[str, Any]) -> None:
        """Update 'latest value' fields and analyse the sequence (in-order readings only)."""
        if status.last_sequence is not None:
            if msg.sequence > status.last_sequence + 1:
                missing = msg.sequence - status.last_sequence - 1
                self._event(db, device, "sequence_gap", f"{missing} reading(s) missing before sequence {msg.sequence}",
                            {"previous_sequence": status.last_sequence, "sequence": msg.sequence, "missing": missing},
                            severity="warning")
                threshold = settings_values["missing_readings_alert_threshold"]
                if missing >= threshold and device.admin_state == AdminState.ACTIVE:
                    alerts.raise_alert(
                        db, device=device, category=AlertCategory.MISSING_READINGS, severity=AlertSeverity.WARNING,
                        title=f"Missing readings from {device.device_uid}",
                        description=f"{missing} consecutive reading(s) were not received (sequence "
                                    f"{status.last_sequence} → {msg.sequence}). Check radio/network quality.",
                        measured_value=missing, threshold_value=threshold, unit="readings",
                    )
            elif msg.sequence <= status.last_sequence:
                self._event(db, device, "sequence_reset",
                            f"Sequence restarted at {msg.sequence} (previous {status.last_sequence}); device reboot?",
                            {"previous_sequence": status.last_sequence, "sequence": msg.sequence})
        status.last_sequence = msg.sequence
        status.last_reading_recorded_at = recorded_at
        status.last_reading_received_at = now
        if msg.temperature_c is not None:
            status.last_temperature_c = msg.temperature_c
        if msg.humidity_rh is not None:
            status.last_humidity_rh = msg.humidity_rh
        if msg.battery_percentage is not None:
            status.battery_percentage = _round(msg.battery_percentage)
        if msg.signal_strength is not None:
            status.signal_strength_dbm = _round(msg.signal_strength)

    # --- status / heartbeat -----------------------------------------------------------------------
    def _handle_status(self, db: Session, publisher: Device, data: Any, result: ProcessResult) -> None:
        try:
            msg = StatusMessage.model_validate(data)
        except ValidationError as exc:
            errors = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:5]]
            self._reject(db, publisher, publisher.device_uid, "invalid status message", {"errors": errors}, result)
            return
        if msg.device_id != publisher.device_uid:
            self._reject(db, publisher, msg.device_id, "status device_id does not match publisher", None, result,
                         severity="warning")
            return
        now = self.clock()
        db.flush()
        status = db.execute(select(DeviceStatus).where(DeviceStatus.device_id == publisher.id).with_for_update()
                            .execution_options(populate_existing=True)
                            ).scalar_one()
        result.accepted += 1
        if msg.status == "offline":
            if status.connectivity == Connectivity.ONLINE:
                status.connectivity = Connectivity.OFFLINE
                status.connectivity_changed_at = now
            self._event(db, publisher, "disconnected",
                        f"Device reported offline ({msg.reason or 'last will'})", {"reason": msg.reason},
                        severity="warning")
            return
        self._mark_seen(db, publisher, status, now)
        if msg.battery_percentage is not None:
            status.battery_percentage = _round(msg.battery_percentage)
            check_battery(db, publisher, status.battery_percentage, system_settings.get_all(db, use_cache=True))
        if msg.signal_strength is not None:
            status.signal_strength_dbm = _round(msg.signal_strength)
        if msg.firmware_version:
            status.firmware_version = msg.firmware_version

    # --- helpers ---------------------------------------------------------------------------------
    def _mark_seen(self, db: Session, device: Device, status: DeviceStatus, now: datetime) -> None:
        status.last_seen_at = now
        if status.connectivity != Connectivity.ONLINE:
            previous = status.connectivity
            status.connectivity = Connectivity.ONLINE
            status.connectivity_changed_at = now
            self._event(db, device, "online",
                        "First communication received" if previous == Connectivity.UNKNOWN else "Communication restored",
                        {"previous": previous.value})
            category = AlertCategory.GATEWAY_OFFLINE if device.device_type == DeviceType.GATEWAY \
                else AlertCategory.SENSOR_OFFLINE
            alerts.clear_condition(db, alerts.device_dedup_key(device.id, category), now)

    def _device_by_uid(self, db: Session, uid: str) -> Device | None:
        return db.execute(select(Device).where(Device.device_uid == uid)).unique().scalar_one_or_none()

    def _event(self, db: Session, device: Device | None, event_type: str, message: str,
               details: dict[str, Any] | None, severity: str = "info", device_uid: str | None = None) -> None:
        db.add(DeviceEvent(device_id=device.id if device else None, device_uid=device.device_uid if device else device_uid,
                           event_type=event_type, severity=severity, message=message, details=details,
                           occurred_at=self.clock()))

    def _reject(self, db: Session, device: Device | None, device_uid: str, reason: str,
                details: dict[str, Any] | None, result: ProcessResult, severity: str = "warning") -> None:
        result.rejected += 1
        result.errors.append(reason)
        log.warning("telemetry rejected", extra={"device": device_uid, "reason": reason, "details": details})
        self._event(db, device, "message_rejected", f"Message rejected: {reason}", details, severity,
                    device_uid=device_uid[:64])


def _round(value: float | None) -> int | None:
    return None if value is None else int(round(value))
