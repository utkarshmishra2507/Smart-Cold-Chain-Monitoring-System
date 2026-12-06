"""Audit trail endpoints (read-only — there is deliberately no write/edit/delete endpoint)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.audit import AuditEventOut, AuditVerifyOut
from app.schemas.common import Page
from app.security.dependencies import Principal, require
from app.security.permissions import P
from app.services.audit import verify_chain
from app.services.audit_queries import AuditFilter, search

router = APIRouter(prefix="/audit-events", tags=["audit"])


@router.get("", response_model=Page[AuditEventOut])
def list_audit_events(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    action: str | None = None,
    actor: str | None = None,
    search_text: str | None = Query(default=None, alias="q"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: Principal = Depends(require(P.AUDIT_VIEW)),
    db: Session = Depends(get_db),
) -> Page[AuditEventOut]:
    f = AuditFilter(date_from, date_to, entity_type, entity_id, action, actor, search_text)
    rows, total = search(db, f, limit, offset)
    return Page(items=[AuditEventOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/verify", response_model=AuditVerifyOut)
def verify(_: Principal = Depends(require(P.AUDIT_VIEW)), db: Session = Depends(get_db)) -> AuditVerifyOut:
    result = verify_chain(db)
    return AuditVerifyOut(valid=result.valid, checked=result.checked, first_invalid_id=result.first_invalid_id,
                          problem=result.problem)
