"""Excursion investigation workflow endpoints.

Route permissions gate each step; the service layer additionally enforces the workflow state
machine and that only a Quality Manager can record the quality decision and close.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.serializers import alerts_out, excursion_out, user_names
from app.database.session import get_db
from app.models.alert import Alert
from app.models.enums import ConditionStatus, ExcursionStatus, Metric, RoleName
from app.models.excursion import Excursion
from app.models.profile import MonitoringProfileVersion
from app.schemas.audit import AuditEventOut
from app.schemas.common import Page
from app.schemas.excursions import (
    CloseIn,
    CorrectiveActionIn,
    CorrectiveActionOut,
    CorrectiveActionUpdateIn,
    ExcursionDetailOut,
    ExcursionOut,
    InvestigationIn,
    NoteIn,
    QualityDecisionIn,
    ResolveIn,
    ReturnIn,
)
from app.schemas.profiles import ProfileVersionOut
from app.security.dependencies import Principal, require
from app.security.permissions import P
from app.services import excursions as svc

router = APIRouter(prefix="/excursions", tags=["excursions"])
VIEW = require(P.EXCURSION_VIEW)

DISCLAIMER = (
    "The system records environmental conditions only. It does not determine whether any product is "
    "safe or unsafe: product disposition is a documented decision by an authorised Quality Manager, "
    "based on product stability data and applicable procedures."
)


def allowed_actions(e: Excursion, p: Principal) -> list[str]:
    """Actions the caller may perform now (UI hint only — the API enforces every rule itself)."""
    actions: list[str] = []
    s = e.status
    if s == ExcursionStatus.OPEN and p.has(P.EXCURSION_ACKNOWLEDGE):
        actions.append("acknowledge")
    if s in (ExcursionStatus.ACKNOWLEDGED, ExcursionStatus.UNDER_INVESTIGATION) and p.has(P.EXCURSION_INVESTIGATE):
        actions += ["record_investigation", "add_corrective_action"]
    if (s == ExcursionStatus.UNDER_INVESTIGATION and p.has(P.EXCURSION_RESOLVE)
            and e.condition_status == ConditionStatus.RECOVERED):
        actions.append("resolve")
    is_qm = p.user.role.name == RoleName.QUALITY_MANAGER
    if s == ExcursionStatus.RESOLVED and is_qm and p.has(P.EXCURSION_QUALITY_DECISION):
        actions += ["record_quality_decision", "return_to_investigation"]
        if e.quality_decision is not None and p.has(P.EXCURSION_CLOSE):
            actions.append("close")
    return actions


def detail(db: Session, e: Excursion, p: Principal) -> ExcursionDetailOut:
    db.refresh(e)
    actions = sorted(e.corrective_actions, key=lambda a: a.id)
    ids = [e.acknowledged_by_id, e.investigated_by_id, e.resolved_by_id, e.quality_reviewed_by_id, e.closed_by_id]
    for a in actions:
        ids += [a.assigned_to_id, a.created_by_id, a.completed_by_id]
    names = user_names(db, ids)

    def n(uid: int | None) -> str | None:
        return names.get(uid) if uid else None

    version = db.get(MonitoringProfileVersion, e.profile_version_id) if e.profile_version_id else None
    profile = None
    if version is not None:
        profile = {"name": version.profile.name, **ProfileVersionOut.model_validate(version).model_dump(mode="json")}
    alerts = list(db.execute(select(Alert).where(Alert.excursion_id == e.id).order_by(Alert.id)).unique().scalars())
    base = excursion_out(e).model_dump()
    return ExcursionDetailOut(
        **base,
        acknowledged_at=e.acknowledged_at, acknowledged_by=n(e.acknowledged_by_id),
        acknowledgement_note=e.acknowledgement_note, root_cause=e.root_cause,
        investigation_notes=e.investigation_notes, investigated_at=e.investigated_at,
        investigated_by=n(e.investigated_by_id), resolution_summary=e.resolution_summary,
        resolved_at=e.resolved_at, resolved_by=n(e.resolved_by_id), quality_justification=e.quality_justification,
        quality_reviewed_at=e.quality_reviewed_at, quality_reviewed_by=n(e.quality_reviewed_by_id),
        closure_notes=e.closure_notes, closed_at=e.closed_at, closed_by=n(e.closed_by_id), profile=profile,
        corrective_actions=[CorrectiveActionOut(
            id=a.id, action_type=a.action_type, description=a.description, status=a.status,
            assigned_to_id=a.assigned_to_id, assigned_to=n(a.assigned_to_id), due_date=a.due_date,
            created_at=a.created_at, created_by=n(a.created_by_id), completed_at=a.completed_at,
            completed_by=n(a.completed_by_id), completion_notes=a.completion_notes) for a in actions],
        alerts=alerts_out(db, alerts),
        timeline=[AuditEventOut.model_validate(ev) for ev in svc.timeline(db, e)],
        allowed_actions=allowed_actions(e, p),
        disclaimer=DISCLAIMER,
    )


@router.get("", response_model=Page[ExcursionOut])
def list_excursions(
    status: list[ExcursionStatus] | None = Query(default=None),
    condition: ConditionStatus | None = None,
    metric: Metric | None = None,
    device_id: int | None = None,
    site_id: int | None = None,
    area_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: Principal = Depends(VIEW),
    db: Session = Depends(get_db),
) -> Page[ExcursionOut]:
    f = svc.ExcursionFilter(status, condition, metric, device_id, site_id, area_id, date_from, date_to)
    rows, total = svc.search(db, f, limit, offset)
    return Page(items=[excursion_out(e) for e in rows], total=total, limit=limit, offset=offset)


@router.get("/{excursion_id}", response_model=ExcursionDetailOut)
def get_excursion(excursion_id: int, p: Principal = Depends(VIEW), db: Session = Depends(get_db)
                  ) -> ExcursionDetailOut:
    return detail(db, svc.get_excursion(db, excursion_id), p)


@router.post("/{excursion_id}/acknowledge", response_model=ExcursionDetailOut)
def acknowledge(excursion_id: int, body: NoteIn, p: Principal = Depends(require(P.EXCURSION_ACKNOWLEDGE)),
                db: Session = Depends(get_db)) -> ExcursionDetailOut:
    return detail(db, svc.acknowledge(db, p.actor, excursion_id, body.note), p)


@router.post("/{excursion_id}/investigation", response_model=ExcursionDetailOut)
def record_investigation(excursion_id: int, body: InvestigationIn,
                         p: Principal = Depends(require(P.EXCURSION_INVESTIGATE)),
                         db: Session = Depends(get_db)) -> ExcursionDetailOut:
    e = svc.record_investigation(db, p.actor, excursion_id, body.root_cause, body.investigation_notes)
    return detail(db, e, p)


@router.post("/{excursion_id}/corrective-actions", response_model=ExcursionDetailOut, status_code=201)
def add_corrective_action(excursion_id: int, body: CorrectiveActionIn,
                          p: Principal = Depends(require(P.EXCURSION_INVESTIGATE)),
                          db: Session = Depends(get_db)) -> ExcursionDetailOut:
    svc.add_corrective_action(db, p.actor, excursion_id, action_type=body.action_type, description=body.description,
                              assigned_to_id=body.assigned_to_id, due_date=body.due_date)
    return detail(db, svc.get_excursion(db, excursion_id), p)


@router.post("/corrective-actions/{action_id}", response_model=ExcursionDetailOut)
def update_corrective_action(action_id: int, body: CorrectiveActionUpdateIn,
                             p: Principal = Depends(require(P.EXCURSION_INVESTIGATE)),
                             db: Session = Depends(get_db)) -> ExcursionDetailOut:
    action = svc.update_corrective_action(db, p.actor, action_id, body.status, body.notes)
    return detail(db, svc.get_excursion(db, action.excursion_id), p)


@router.post("/{excursion_id}/resolve", response_model=ExcursionDetailOut)
def resolve(excursion_id: int, body: ResolveIn, p: Principal = Depends(require(P.EXCURSION_RESOLVE)),
            db: Session = Depends(get_db)) -> ExcursionDetailOut:
    return detail(db, svc.resolve(db, p.actor, excursion_id, body.summary), p)


@router.post("/{excursion_id}/quality-decision", response_model=ExcursionDetailOut)
def quality_decision(excursion_id: int, body: QualityDecisionIn,
                     p: Principal = Depends(require(P.EXCURSION_QUALITY_DECISION)),
                     db: Session = Depends(get_db)) -> ExcursionDetailOut:
    e = svc.record_quality_decision(db, p.actor, excursion_id, body.decision, body.justification)
    return detail(db, e, p)


@router.post("/{excursion_id}/return-to-investigation", response_model=ExcursionDetailOut)
def return_to_investigation(excursion_id: int, body: ReturnIn,
                            p: Principal = Depends(require(P.EXCURSION_QUALITY_DECISION)),
                            db: Session = Depends(get_db)) -> ExcursionDetailOut:
    return detail(db, svc.return_to_investigation(db, p.actor, excursion_id, body.reason), p)


@router.post("/{excursion_id}/close", response_model=ExcursionDetailOut)
def close(excursion_id: int, body: CloseIn, p: Principal = Depends(require(P.EXCURSION_CLOSE)),
          db: Session = Depends(get_db)) -> ExcursionDetailOut:
    return detail(db, svc.close(db, p.actor, excursion_id, body.closure_notes), p)
