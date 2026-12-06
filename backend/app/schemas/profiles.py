from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class ProfileLimits(BaseModel):
    temp_min_c: float = Field(ge=-100, le=150)
    temp_max_c: float = Field(ge=-100, le=150)
    humidity_min_rh: float | None = Field(default=None, ge=0, le=100)
    humidity_max_rh: float | None = Field(default=None, ge=0, le=100)
    excursion_delay_seconds: int = Field(ge=0, le=86_400, description="Required duration before excursion activation")
    recovery_delay_seconds: int = Field(ge=0, le=86_400, description="Required in-range duration before recovery")
    temp_hysteresis_c: float = Field(default=0.3, ge=0, le=10)
    humidity_hysteresis_rh: float = Field(default=2.0, ge=0, le=20)
    measurement_interval_seconds: int = Field(ge=5, le=86_400, description="Maximum permitted logging interval")
    door_open_alert_seconds: int | None = Field(default=None, ge=10, le=86_400)


class ProfileCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    limits: ProfileLimits
    reason: str = Field(min_length=3, max_length=2000)
    effective_from: datetime | None = None


class ProfileVersionIn(BaseModel):
    limits: ProfileLimits
    reason: str = Field(min_length=3, max_length=2000, description="Reason for change (mandatory)")
    effective_from: datetime | None = None


class ProfileUpdateIn(BaseModel):
    description: str | None = Field(default=None, max_length=4000)
    is_active: bool | None = None
    reason: str | None = Field(default=None, max_length=2000)


class ProfileVersionOut(ORMModel):
    id: int
    profile_id: int
    version: int
    temp_min_c: float
    temp_max_c: float
    humidity_min_rh: float | None
    humidity_max_rh: float | None
    excursion_delay_seconds: int
    recovery_delay_seconds: int
    temp_hysteresis_c: float
    humidity_hysteresis_rh: float
    measurement_interval_seconds: int
    door_open_alert_seconds: int | None
    effective_from: datetime
    reason: str
    created_by_id: int | None
    created_at: datetime


class ProfileOut(ORMModel):
    id: int
    name: str
    description: str | None
    is_active: bool
    created_at: datetime
    current_version: ProfileVersionOut | None = None
    latest_version: ProfileVersionOut | None = None
    assigned_area_count: int = 0


class AssignmentIn(BaseModel):
    profile_id: int
    reason: str = Field(min_length=3, max_length=2000)
    effective_from: datetime | None = None


class AssignmentOut(ORMModel):
    id: int
    area_id: int
    profile_id: int
    profile_name: str
    effective_from: datetime
    effective_to: datetime | None
    reason: str
    assigned_by_id: int | None
    created_at: datetime
