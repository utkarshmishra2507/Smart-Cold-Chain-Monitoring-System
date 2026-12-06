from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import CalibrationResult, CalibrationStatus
from app.schemas.common import ORMModel


class MeasurementPoint(BaseModel):
    reference: float = Field(ge=-200, le=200)
    measured: float = Field(ge=-200, le=200)
    unit: str = Field(default="°C", max_length=8)


class CalibrationIn(BaseModel):
    calibrated_on: date
    due_on: date
    provider: str = Field(min_length=2, max_length=200)
    certificate_reference: str = Field(min_length=2, max_length=120)
    result: CalibrationResult
    accuracy: str | None = Field(default=None, max_length=120)
    measurement_results: list[MeasurementPoint] | None = Field(default=None, max_length=50)
    notes: str | None = Field(default=None, max_length=4000)


class CalibrationUpdate(BaseModel):
    calibrated_on: date | None = None
    due_on: date | None = None
    provider: str | None = Field(default=None, min_length=2, max_length=200)
    certificate_reference: str | None = Field(default=None, min_length=2, max_length=120)
    result: CalibrationResult | None = None
    accuracy: str | None = Field(default=None, max_length=120)
    measurement_results: list[MeasurementPoint] | None = Field(default=None, max_length=50)
    notes: str | None = Field(default=None, max_length=4000)
    reason: str = Field(min_length=3, max_length=2000)


class CalibrationOut(ORMModel):
    id: int
    device_id: int
    calibrated_on: date
    due_on: date
    provider: str
    certificate_reference: str
    result: CalibrationResult
    accuracy: str | None
    measurement_results: list[dict[str, Any]] | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class CalibrationOverviewOut(BaseModel):
    device_id: int
    device_uid: str
    device_name: str
    area_code: str | None
    is_simulated: bool
    status: CalibrationStatus
    days_until_due: int | None
    latest: CalibrationOut | None
