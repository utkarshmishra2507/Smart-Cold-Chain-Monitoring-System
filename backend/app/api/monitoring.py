"""Dashboard summary, live overview, chart series and reading tables."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.database.session import get_db
from app.schemas.common import Page
from app.schemas.devices import DeviceStatusOut
from app.schemas.monitoring import (
    AreaTileOut,
    DeviceTileOut,
    ExcursionRef,
    OverviewOut,
    ReadingOut,
    SeriesExcursion,
    SeriesOut,
)
from app.security.dependencies import Principal, require
from app.security.permissions import P
from app.services import monitoring, readings

router = APIRouter(tags=["monitoring"])
VIEW = require(P.MONITORING_VIEW)


def _device_tile(t: monitoring.DeviceTile) -> DeviceTileOut:
    d, h = t.view.device, t.view.health
    e = t.active_excursion
    return DeviceTileOut(
        id=d.id, device_uid=d.device_uid, name=d.name, is_simulated=d.is_simulated, display_status=h.display_status,
        color=t.color, reasons=t.reasons, warnings=h.warnings, calibration_status=h.calibration_status,
        status=DeviceStatusOut.model_validate(d.status) if d.status else None,
        temperature_status=t.temperature_status, humidity_status=t.humidity_status,
        active_excursion=ExcursionRef(id=e.id, code=e.code, metric=e.metric.value, direction=e.direction.value,
                                      started_at=e.started_at, status=e.status.value) if e else None,
        pending_metrics=t.pending_metrics,
    )


@router.get("/monitoring/summary")
def summary(_: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return monitoring.summary(db)


@router.get("/monitoring/overview", response_model=OverviewOut)
def overview(site_id: int | None = None, _: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> OverviewOut:
    tiles, unassigned = monitoring.overview(db, site_id)
    return OverviewOut(
        generated_at=utcnow(),
        areas=[AreaTileOut(
            id=t.area.id, code=t.area.code, name=t.area.name, area_type=t.area.area_type.value,
            site_id=t.area.facility.site_id, site_code=t.area.facility.site.code, facility_code=t.area.facility.code,
            color=t.color, reasons=t.reasons, profile=t.profile, active_alerts=t.active_alerts,
            devices=[_device_tile(d) for d in t.devices]) for t in tiles],
        unassigned_devices=[_device_tile(d) for d in unassigned],
    )


@router.get("/readings/series", response_model=SeriesOut)
def series(
    device_id: int,
    date_from: datetime = Query(alias="from"),
    date_to: datetime = Query(alias="to"),
    bucket: str = Query(default="auto", pattern=r"^(auto|raw|\d{1,6})$"),
    _: Principal = Depends(VIEW),
    db: Session = Depends(get_db),
) -> SeriesOut:
    s = readings.series(db, device_id, date_from, date_to, int(bucket) if bucket.isdigit() else bucket)
    return SeriesOut(
        device_id=s.device.id, device_uid=s.device.device_uid, is_simulated=s.device.is_simulated, start=s.start,
        end=s.end, bucket_seconds=s.bucket_seconds, gap_threshold_seconds=s.gap_threshold_seconds,
        reading_count=s.reading_count, points=s.points, gaps=s.gaps, limits=s.limits,
        excursions=[SeriesExcursion(id=e.id, code=e.code, metric=e.metric.value, direction=e.direction.value,
                                    started_at=e.started_at, ended_at=e.ended_at,
                                    condition_status=e.condition_status.value, status=e.status.value,
                                    detection_mode=e.detection_mode.value) for e in s.excursions],
        notes=s.notes,
    )


@router.get("/readings", response_model=Page[ReadingOut])
def list_readings(
    device_id: int,
    date_from: datetime = Query(alias="from"),
    date_to: datetime = Query(alias="to"),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    _: Principal = Depends(VIEW),
    db: Session = Depends(get_db),
) -> Page[ReadingOut]:
    rows, total = readings.readings_page(db, device_id, date_from, date_to, limit, offset)
    return Page(items=[ReadingOut(
        id=r.id, sequence=r.sequence, recorded_at=r.recorded_at, received_at=r.received_at,
        temperature_c=r.temperature_c, humidity_rh=r.humidity_rh, battery_percentage=r.battery_percentage,
        signal_strength_dbm=r.signal_strength_dbm, door_open=r.door_open,
        temperature_status=r.temperature_status.value, humidity_status=r.humidity_status.value, is_late=r.is_late,
        is_out_of_order=r.is_out_of_order, is_simulated=r.is_simulated, via_gateway_id=r.via_gateway_id,
    ) for r in rows], total=total, limit=limit, offset=offset)
