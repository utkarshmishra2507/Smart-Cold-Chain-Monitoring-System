"""Telemetry helpers: drive the real TelemetryProcessor with a controllable clock."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.config import get_settings
from app.database.session import get_session_factory
from app.iot.processor import ProcessResult, TelemetryProcessor


class Clock:
    def __init__(self, start: datetime | None = None) -> None:
        self.now = start or datetime.now(timezone.utc).replace(microsecond=0)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> datetime:
        self.now += timedelta(seconds=seconds)
        return self.now


def make_processor(clock: Clock) -> TelemetryProcessor:
    return TelemetryProcessor(get_session_factory(), get_settings(), clock=clock)


def reading(uid: str, seq: int, at: datetime, temp: float | None = 5.0, humidity: float | None = 50.0,
            **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"device_id": uid, "sequence": seq, "recorded_at": at.isoformat().replace("+00:00", "Z"),
                            "battery_percentage": 90, "signal_strength": -70, "door_open": False}
    if temp is not None:
        body["temperature_c"] = temp
    if humidity is not None:
        body["humidity_rh"] = humidity
    body.update(extra)
    return body


def send(processor: TelemetryProcessor, uid: str, payload: Any, kind: str = "telemetry") -> ProcessResult:
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return processor.handle(f"coldchain/{uid}/{kind}", raw)


def stream(processor: TelemetryProcessor, clock: Clock, uid: str, temps: list[float], start_seq: int = 1,
           interval: int = 60, humidity: float | None = 50.0, **extra: Any) -> int:
    """Send one reading per interval (advancing the clock); returns next sequence number."""
    seq = start_seq
    for t in temps:
        result = send(processor, uid, reading(uid, seq, clock.now, t, humidity, **extra))
        assert result.accepted == 1, result
        seq += 1
        clock.advance(interval)
    return seq
