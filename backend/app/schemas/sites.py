from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import AreaType, FacilityType
from app.schemas.common import ORMModel


class SiteIn(BaseModel):
    code: str = Field(min_length=3, max_length=40, examples=["SITE-DEL-001"])
    name: str = Field(min_length=1, max_length=200)
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=120)
    timezone: str = Field(default="UTC", max_length=64)
    contact_name: str | None = Field(default=None, max_length=200)
    contact_phone: str | None = Field(default=None, max_length=60)
    contact_email: EmailStr | None = None


class SiteUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=3, max_length=40)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=120)
    timezone: str | None = Field(default=None, max_length=64)
    contact_name: str | None = Field(default=None, max_length=200)
    contact_phone: str | None = Field(default=None, max_length=60)
    contact_email: EmailStr | None = None
    is_active: bool | None = None
    reason: str | None = Field(default=None, max_length=2000)


class SiteOut(ORMModel):
    id: int
    code: str
    name: str
    address: str | None
    city: str | None
    country: str | None
    timezone: str
    contact_name: str | None
    contact_phone: str | None
    contact_email: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class FacilityIn(BaseModel):
    site_id: int
    code: str = Field(min_length=3, max_length=40, examples=["FAC-DEL-WH1"])
    name: str = Field(min_length=1, max_length=200)
    facility_type: FacilityType
    description: str | None = Field(default=None, max_length=4000)


class FacilityUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=3, max_length=40)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    facility_type: FacilityType | None = None
    description: str | None = Field(default=None, max_length=4000)
    is_active: bool | None = None
    reason: str | None = Field(default=None, max_length=2000)


class FacilityOut(ORMModel):
    id: int
    site_id: int
    code: str
    name: str
    facility_type: FacilityType
    description: str | None
    is_active: bool
    created_at: datetime


class AreaIn(BaseModel):
    facility_id: int
    code: str = Field(min_length=3, max_length=40, examples=["AREA-CR-001"])
    name: str = Field(min_length=1, max_length=200)
    area_type: AreaType
    description: str | None = Field(default=None, max_length=4000)


class AreaUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=3, max_length=40)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    area_type: AreaType | None = None
    description: str | None = Field(default=None, max_length=4000)
    is_active: bool | None = None
    reason: str | None = Field(default=None, max_length=2000)


class ProfileRef(BaseModel):
    profile_id: int
    profile_name: str
    effective_from: datetime


class AreaOut(ORMModel):
    id: int
    facility_id: int
    code: str
    name: str
    area_type: AreaType
    description: str | None
    is_active: bool
    created_at: datetime
    site_id: int | None = None
    site_code: str | None = None
    facility_code: str | None = None
    current_profile: ProfileRef | None = None


class AreaNode(BaseModel):
    area: AreaOut
    device_count: int


class FacilityNode(BaseModel):
    facility: FacilityOut
    areas: list[AreaNode]


class SiteNode(BaseModel):
    site: SiteOut
    facilities: list[FacilityNode]
