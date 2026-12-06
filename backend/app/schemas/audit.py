from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.schemas.common import ORMModel


class AuditEventOut(ORMModel):
    id: int
    occurred_at: datetime
    actor_type: str
    actor_user_id: int | None
    actor_name: str
    action: str
    entity_type: str
    entity_id: str | None
    entity_label: str | None
    previous_value: Any | None
    new_value: Any | None
    reason: str | None
    ip_address: str | None
    hash: str


class AuditVerifyOut(BaseModel):
    valid: bool
    checked: int
    first_invalid_id: int | None
    problem: str | None
