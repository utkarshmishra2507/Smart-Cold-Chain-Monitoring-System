from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.models.enums import CalibrationStatus, DeviceDisplayStatus
from app.schemas.devices import DeviceStatusOut


class ExcursionRef(BaseModel):
    id: int
    code: str
    metric: str
    direction: str
    started_at: datetime
    status: str


class DeviceTileOut(BaseModel):
    id: int
    device_uid: str
    name: str
    is_simulated: bool
    display_status: DeviceDisplayStatus
    color: str
    reasons: list[str]
    warnings: list[str]
    calibration_status: CalibrationStatus
    status: DeviceStatusOut | None
    temperature_status: str | None
    humidity_status: str | None
    active_excursion: ExcursionRef | None
    pending_metrics: list[str]


class AreaTileOut(BaseModel):
    id: int
    code: str
    name: str
    area_type: str
    site_id: int
    site_code: str
    facility_code: str
    color: str
    reasons: list[str]
    profile: dict[str, Any] | None
    active_alerts: int
    devices: list[DeviceTileOut]


class OverviewOut(BaseModel):
    generated_at: datetime
    areas: list[AreaTileOut]
    unassigned_devices: list[DeviceTileOut]


class SeriesExcursion(BaseModel):
    id: int
    code: str
    metric: str
    direction: str
    started_at: datetime
    ended_at: datetime | None
    condition_status: str
    status: str
    detection_mode: str


class SeriesOut(BaseModel):
    device_id: int
    device_uid: str
    is_simulated: bool
    start: datetime
    end: datetime
    bucket_seconds: int | None
    gap_threshold_seconds: float
    reading_count: int
    points: list[dict[str, Any]]
    gaps: list[dict[str, datetime]]
    limits: list[dict[str, Any]]
    excursions: list[SeriesExcursion]
    notes: list[str]


class ReadingOut(BaseModel):
    id: int
    sequence: int
    recorded_at: datetime
    received_at: datetime
    temperature_c: float | None
    humidity_rh: float | None
    battery_percentage: int | None
    signal_strength_dbm: int | None
    door_open: bool | None
    temperature_status: str
    humidity_status: str
    is_late: bool
    is_out_of_order: bool
    is_simulated: bool
    via_gateway_id: int | None
