"""Read-side queries over the audit trail (shared by the API and the audit report)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent


@dataclass
class AuditFilter:
    date_from: datetime | None = None
    date_to: datetime | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    action: str | None = None
    actor: str | None = None
    search: str | None = None


def _apply(stmt: Select, f: AuditFilter) -> Select:
    if f.date_from:
        stmt = stmt.where(AuditEvent.occurred_at >= f.date_from)
    if f.date_to:
        stmt = stmt.where(AuditEvent.occurred_at < f.date_to)
    if f.entity_type:
        stmt = stmt.where(AuditEvent.entity_type == f.entity_type)
    if f.entity_id:
        stmt = stmt.where(AuditEvent.entity_id == f.entity_id)
    if f.action:
        stmt = stmt.where(AuditEvent.action.startswith(f.action))
    if f.actor:
        stmt = stmt.where(AuditEvent.actor_name.ilike(f"%{f.actor}%"))
    if f.search:
        like = f"%{f.search}%"
        stmt = stmt.where(or_(AuditEvent.entity_label.ilike(like), AuditEvent.action.ilike(like),
                              AuditEvent.reason.ilike(like)))
    return stmt


def search(db: Session, f: AuditFilter, limit: int = 100, offset: int = 0) -> tuple[list[AuditEvent], int]:
    total = db.execute(_apply(select(func.count()).select_from(AuditEvent), f)).scalar_one()
    rows = db.execute(
        _apply(select(AuditEvent), f).order_by(AuditEvent.id.desc()).limit(limit).offset(offset)
    ).scalars().all()
    return list(rows), total


def all_matching(db: Session, f: AuditFilter, cap: int = 50_000) -> list[AuditEvent]:
    return list(db.execute(_apply(select(AuditEvent), f).order_by(AuditEvent.id).limit(cap)).scalars())
