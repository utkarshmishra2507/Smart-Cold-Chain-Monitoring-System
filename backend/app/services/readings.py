"""Reading queries for charts and tables.

* Raw readings when the range is short; otherwise ``date_bin`` buckets (avg/min/max).
* Data gaps are reported explicitly and a ``null`` point is inserted inside each gap so charts
  break the line instead of interpolating across missing data.
* Limit bands come from the profile version that was *applied to each stored reading*, so
  historical charts show the limits that were valid at the time.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError
from app.core.timeutil import ensure_utc, utcnow
from app.models.device import Device
from app.models.excursion import Excursion
from app.models.profile import MonitoringProfileVersion
from app.models.telemetry import SensorReading
from app.services.devices import get_device

NICE_BUCKETS = [5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400]
MAX_POINTS = 720
MAX_RANGE_DAYS = 400


@dataclass
class Series:
    device: Device
    start: datetime
    end: datetime
    bucket_seconds: int | None  # None = raw readings
    points: list[dict[str, Any]]
    gaps: list[dict[str, datetime]]
    limits: list[dict[str, Any]]
    excursions: list[Excursion]
    reading_count: int
    gap_threshold_seconds: float
    notes: list[str] = field(default_factory=list)


def validate_range(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    start, end = ensure_utc(start), ensure_utc(end)
    if end <= start:
        raise BusinessRuleError("'to' must be after 'from'")
    if end - start > timedelta(days=MAX_RANGE_DAYS):
        raise BusinessRuleError(f"range longer than {MAX_RANGE_DAYS} days")
    return start, end


def choose_bucket(range_seconds: float, interval_seconds: int) -> int | None:
    if range_seconds / max(interval_seconds, 1) <= MAX_POINTS:
        return None
    target = range_seconds / MAX_POINTS
    return next((b for b in NICE_BUCKETS if b >= target), NICE_BUCKETS[-1])


def _raw_points(db: Session, device_id: int, start: datetime, end: datetime) -> list[dict[str, Any]]:
    rows = db.execute(
        select(SensorReading.recorded_at, SensorReading.temperature_c, SensorReading.humidity_rh,
               SensorReading.temperature_status, SensorReading.humidity_status, SensorReading.is_late)
        .where(SensorReading.device_id == device_id, SensorReading.recorded_at >= start,
               SensorReading.recorded_at < end)
        .order_by(SensorReading.recorded_at, SensorReading.sequence)
    ).all()
    return [{"t": r.recorded_at, "temperature_c": r.temperature_c, "humidity_rh": r.humidity_rh,
             "temperature_status": r.temperature_status.value, "humidity_status": r.humidity_status.value,
             "is_late": r.is_late, "count": 1} for r in rows]


def _bucket_points(db: Session, device_id: int, start: datetime, end: datetime, bucket: int) -> list[dict[str, Any]]:
    rows = db.execute(text("""
        SELECT date_bin(make_interval(secs => :bucket), recorded_at, TIMESTAMPTZ '2000-01-01 00:00:00+00') AS bucket_start,
               avg(temperature_c) AS t_avg, min(temperature_c) AS t_min, max(temperature_c) AS t_max,
               avg(humidity_rh) AS h_avg, min(humidity_rh) AS h_min, max(humidity_rh) AS h_max,
               count(*) AS n,
               bool_or(temperature_status IN ('high', 'low')) AS t_out,
               bool_or(humidity_status IN ('high', 'low')) AS h_out
          FROM sensor_readings
         WHERE device_id = :device_id AND recorded_at >= :start AND recorded_at < :end
         GROUP BY 1 ORDER BY 1
    """), {"bucket": bucket, "device_id": device_id, "start": start, "end": end}).all()

    def r2(v: float | None) -> float | None:
        return None if v is None else round(float(v), 2)

    return [{"t": r.bucket_start, "temperature_c": r2(r.t_avg), "temperature_min_c": r2(r.t_min),
             "temperature_max_c": r2(r.t_max), "humidity_rh": r2(r.h_avg), "humidity_min_rh": r2(r.h_min),
             "humidity_max_rh": r2(r.h_max), "count": r.n, "any_temperature_out_of_range": r.t_out,
             "any_humidity_out_of_range": r.h_out} for r in rows]


def _with_gaps(points: list[dict[str, Any]], threshold: float, start: datetime, end: datetime,
               data_since: datetime) -> tuple[list[dict[str, Any]], list[dict[str, datetime]]]:
    gaps: list[dict[str, datetime]] = []
    out: list[dict[str, Any]] = []
    now = utcnow()
    lead_from = max(start, data_since)
    if points and (points[0]["t"] - lead_from).total_seconds() > threshold:
        gaps.append({"start": lead_from, "end": points[0]["t"]})
    for prev, cur in zip([None, *points[:-1]], points, strict=True):
        if prev is not None and (cur["t"] - prev["t"]).total_seconds() > threshold:
            gaps.append({"start": prev["t"], "end": cur["t"]})
            out.append({"t": prev["t"] + (cur["t"] - prev["t"]) / 2, "gap": True})  # breaks the line
        out.append(cur)
    tail_end = min(end, now)
    if points and (tail_end - points[-1]["t"]).total_seconds() > threshold:
        gaps.append({"start": points[-1]["t"], "end": tail_end})
    if not points and tail_end > lead_from:
        gaps.append({"start": lead_from, "end": tail_end})
    return out, gaps


def _limits(db: Session, device_id: int, start: datetime, end: datetime) -> list[dict[str, Any]]:
    rows = db.execute(
        select(SensorReading.profile_version_id, func.min(SensorReading.recorded_at),
               func.max(SensorReading.recorded_at))
        .where(SensorReading.device_id == device_id, SensorReading.recorded_at >= start,
               SensorReading.recorded_at < end, SensorReading.profile_version_id.is_not(None))
        .group_by(SensorReading.profile_version_id).order_by(func.min(SensorReading.recorded_at))
    ).all()
    out = []
    for version_id, first, last in rows:
        v = db.get(MonitoringProfileVersion, version_id)
        if v is None:
            continue
        out.append({"profile_version_id": v.id, "profile_name": v.profile.name, "version": v.version,
                    "from": first, "to": last, "temp_min_c": v.temp_min_c, "temp_max_c": v.temp_max_c,
                    "humidity_min_rh": v.humidity_min_rh, "humidity_max_rh": v.humidity_max_rh})
    return out


def series(db: Session, device_id: int, start: datetime, end: datetime, bucket: str | int = "auto") -> Series:
    device = get_device(db, device_id)
    start, end = validate_range(start, end)
    interval = device.measurement_interval_seconds
    if bucket == "auto":
        bucket_s = choose_bucket((end - start).total_seconds(), interval)
    elif bucket == "raw":
        bucket_s = None
        if (end - start).total_seconds() / max(interval, 1) > 20_000:
            raise BusinessRuleError("range too long for raw readings; use a bucket")
    else:
        bucket_s = int(bucket)
        if bucket_s not in NICE_BUCKETS:
            raise BusinessRuleError(f"bucket must be one of {NICE_BUCKETS}")
    points = _raw_points(db, device.id, start, end) if bucket_s is None else \
        _bucket_points(db, device.id, start, end, bucket_s)
    threshold = max(3.0 * interval, 1.5 * (bucket_s or 0))
    first_reading = db.execute(select(func.min(SensorReading.recorded_at))
                               .where(SensorReading.device_id == device.id)).scalar_one()
    data_since = max(device.created_at, first_reading) if first_reading else device.created_at
    points, gaps = _with_gaps(points, threshold, start, end, data_since)
    excursions = list(db.execute(select(Excursion).where(
        Excursion.device_id == device.id, Excursion.started_at < end,
        (Excursion.ended_at.is_(None)) | (Excursion.ended_at >= start),
    ).order_by(Excursion.started_at)).unique().scalars())
    count = sum(p.get("count", 0) for p in points)
    notes = []
    if device.is_simulated:
        notes.append("SIMULATED DATA — generated by the device simulator, not a physical sensor.")
    return Series(device, start, end, bucket_s, points, gaps, _limits(db, device.id, start, end), excursions,
                  count, threshold, notes)


def readings_page(db: Session, device_id: int, start: datetime, end: datetime, limit: int, offset: int
                  ) -> tuple[list[SensorReading], int]:
    get_device(db, device_id)
    start, end = validate_range(start, end)
    base = select(SensorReading).where(SensorReading.device_id == device_id, SensorReading.recorded_at >= start,
                                       SensorReading.recorded_at < end)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(SensorReading.recorded_at.desc(), SensorReading.sequence.desc())
                      .limit(limit).offset(offset)).scalars().all()
    return list(rows), total
