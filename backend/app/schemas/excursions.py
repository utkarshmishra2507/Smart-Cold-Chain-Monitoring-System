from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import (
    ConditionStatus,
    CorrectiveActionStatus,
    CorrectiveActionType,
    DetectionMode,
    Direction,
    ExcursionStatus,
    Metric,
    QualityDecision,
)
from app.schemas.alerts import AlertOut, LocationRef
from app.schemas.audit import AuditEventOut


class ExcursionOut(BaseModel):
    id: int
    code: str
    device_id: int
    device_uid: str
    location: LocationRef
    metric: Metric
    direction: Direction
    unit: str
    limit_value: float
    peak_value: float
    detection_mode: DetectionMode
    is_simulated: bool
    started_at: datetime
    detected_at: datetime
    ended_at: datetime | None
    duration_seconds: int
    condition_status: ConditionStatus
    status: ExcursionStatus
    reading_count: int
    temperature_min_c: float | None
    temperature_max_c: float | None
    humidity_min_rh: float | None
    humidity_max_rh: float | None
    profile_version_id: int | None
    quality_decision: QualityDecision | None


class CorrectiveActionOut(BaseModel):
    id: int
    action_type: CorrectiveActionType
    description: str
    status: CorrectiveActionStatus
    assigned_to_id: int | None
    assigned_to: str | None
    due_date: date | None
    created_at: datetime
    created_by: str | None
    completed_at: datetime | None
    completed_by: str | None
    completion_notes: str | None


class ExcursionDetailOut(ExcursionOut):
    acknowledged_at: datetime | None
    acknowledged_by: str | None
    acknowledgement_note: str | None
    root_cause: str | None
    investigation_notes: str | None
    investigated_at: datetime | None
    investigated_by: str | None
    resolution_summary: str | None
    resolved_at: datetime | None
    resolved_by: str | None
    quality_justification: str | None
    quality_reviewed_at: datetime | None
    quality_reviewed_by: str | None
    closure_notes: str | None
    closed_at: datetime | None
    closed_by: str | None
    profile: dict[str, Any] | None
    corrective_actions: list[CorrectiveActionOut]
    alerts: list[AlertOut]
    timeline: list[AuditEventOut]
    allowed_actions: list[str]
    disclaimer: str


class NoteIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class InvestigationIn(BaseModel):
    root_cause: str = Field(min_length=3, max_length=4000)
    investigation_notes: str | None = Field(default=None, max_length=10000)


class CorrectiveActionIn(BaseModel):
    action_type: CorrectiveActionType
    description: str = Field(min_length=3, max_length=4000)
    assigned_to_id: int | None = None
    due_date: date | None = None


class CorrectiveActionUpdateIn(BaseModel):
    status: CorrectiveActionStatus
    notes: str = Field(min_length=3, max_length=4000)


class ResolveIn(BaseModel):
    summary: str = Field(min_length=3, max_length=10000)


class QualityDecisionIn(BaseModel):
    decision: QualityDecision
    justification: str = Field(min_length=10, max_length=10000)


class ReturnIn(BaseModel):
    reason: str = Field(min_length=3, max_length=4000)


class CloseIn(BaseModel):
    closure_notes: str | None = Field(default=None, max_length=10000)
