from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import AlertCategory, AlertSeverity, AlertStatus
from app.schemas.common import ORMModel


class LocationRef(BaseModel):
    site_id: int | None = None
    site_code: str | None = None
    area_id: int | None = None
    area_code: str | None = None
    area_name: str | None = None


class AlertOut(ORMModel):
    id: int
    code: str
    category: AlertCategory
    severity: AlertSeverity
    status: AlertStatus
    is_active: bool
    is_simulated: bool
    title: str
    description: str
    measured_value: float | None
    threshold_value: float | None
    unit: str | None
    device_id: int | None
    device_uid: str | None = None
    location: LocationRef
    excursion_id: int | None
    excursion_code: str | None = None
    detected_at: datetime
    last_occurred_at: datetime
    occurrence_count: int
    cleared_at: datetime | None
    acknowledged_at: datetime | None
    acknowledged_by: str | None = None
    acknowledgement_note: str | None
    assigned_to_id: int | None
    assigned_to: str | None = None
    assigned_at: datetime | None
    resolved_at: datetime | None
    resolved_by: str | None = None
    resolution_notes: str | None
    escalation_level: int
    escalated_at: datetime | None


class AlertAckIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class AlertAssignIn(BaseModel):
    user_id: int | None


class AlertResolveIn(BaseModel):
    notes: str = Field(min_length=3, max_length=4000)


class AlertCounts(BaseModel):
    open: int
    acknowledged: int
    active_critical: int
    active_warning: int
    active_info: int


class NotificationOut(ORMModel):
    id: int
    alert_id: int | None
    severity: str
    title: str
    message: str
    link: str | None
    created_at: datetime
    read_at: datetime | None


class NotificationList(BaseModel):
    items: list[NotificationOut]
    unread: int
    email_enabled: bool
