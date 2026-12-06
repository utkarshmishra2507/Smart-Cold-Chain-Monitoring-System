"""Excursions: creation and statistics (rules engine) and the investigation workflow (users).

Workflow:  open ─ack→ acknowledged ─investigation→ under_investigation ─resolve→ resolved
           ─quality decision + close (quality manager only)→ closed
The environmental condition (active / recovered) is maintained by the rules engine and is
independent of the workflow status. The system never decides product disposition.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, NotFoundError
from app.core.timeutil import utcnow
from app.models.alert import Alert
from app.models.audit import AuditEvent
from app.models.device import Device
from app.models.enums import (
    AlertStatus,
    ConditionStatus,
    CorrectiveActionStatus,
    CorrectiveActionType,
    DetectionMode,
    Direction,
    ExcursionStatus,
    Metric,
    QualityDecision,
    RoleName,
)
from app.models.excursion import CorrectiveAction, Excursion
from app.models.profile import MonitoringProfileVersion
from app.models.telemetry import SensorReading
from app.models.user import User
from app.services import audit
from app.services.audit import Actor

SYSTEM = Actor.system("rules-engine")
WORKFLOW_FIELDS = (
    "status", "root_cause", "investigation_notes", "resolution_summary", "quality_decision",
    "quality_justification", "closure_notes",
)


# --- system side -------------------------------------------------------------------------------

def open_excursion(
    db: Session,
    *,
    device: Device,
    metric: Metric,
    direction: Direction,
    started_at: datetime,
    detected_at: datetime,
    version: MonitoringProfileVersion | None,
    limit_value: float,
    current_value: float,
    mode: DetectionMode = DetectionMode.REAL_TIME,
    ended_at: datetime | None = None,
    actor: Actor = SYSTEM,
) -> Excursion:
    area = device.area
    excursion = Excursion(
        device_id=device.id,
        area_id=area.id if area else None,
        site_id=area.facility.site_id if area else None,
        metric=metric,
        direction=direction,
        profile_version_id=version.id if version else None,
        limit_value=limit_value,
        detection_mode=mode,
        is_simulated=device.is_simulated,
        started_at=started_at,
        detected_at=detected_at,
        ended_at=ended_at,
        condition_status=ConditionStatus.RECOVERED if ended_at else ConditionStatus.ACTIVE,
        peak_value=current_value,
        status=ExcursionStatus.OPEN,
    )
    db.add(excursion)
    db.flush()
    refresh_stats(db, excursion, until=ended_at or detected_at)
    audit.record(db, actor, "excursion.created", "excursion", excursion.id, entity_label=excursion.code, new={
        "device": device.device_uid, "metric": metric.value, "direction": direction.value,
        "started_at": started_at, "limit_value": limit_value, "peak_value": excursion.peak_value,
        "detection_mode": mode.value, "profile_version_id": excursion.profile_version_id,
    })
    return excursion


def refresh_stats(db: Session, excursion: Excursion, until: datetime | None = None) -> None:
    """Recompute statistics from stored readings in [started_at, ended_at or until]."""
    end = excursion.ended_at or until or utcnow()
    row = db.execute(
        select(
            func.count(SensorReading.id),
            func.min(SensorReading.temperature_c), func.max(SensorReading.temperature_c),
            func.min(SensorReading.humidity_rh), func.max(SensorReading.humidity_rh),
        ).where(
            SensorReading.device_id == excursion.device_id,
            SensorReading.recorded_at >= excursion.started_at,
            SensorReading.recorded_at <= end,
        )
    ).one()
    count, tmin, tmax, hmin, hmax = row
    excursion.reading_count = int(count or 0)
    excursion.temperature_min_c, excursion.temperature_max_c = tmin, tmax
    excursion.humidity_min_rh, excursion.humidity_max_rh = hmin, hmax
    if excursion.metric == Metric.TEMPERATURE:
        peak = tmax if excursion.direction == Direction.HIGH else tmin
    else:
        peak = hmax if excursion.direction == Direction.HIGH else hmin
    if peak is not None:
        excursion.peak_value = peak


def mark_recovered(db: Session, excursion: Excursion, ended_at: datetime) -> None:
    excursion.ended_at = ended_at
    excursion.condition_status = ConditionStatus.RECOVERED
    refresh_stats(db, excursion)
    audit.record(db, SYSTEM, "excursion.recovered", "excursion", excursion.id, entity_label=excursion.code,
                 new={"ended_at": ended_at, "duration_seconds": duration_seconds(excursion),
                      "peak_value": excursion.peak_value})


def duration_seconds(excursion: Excursion, now: datetime | None = None) -> int:
    end = excursion.ended_at or now or utcnow()
    return max(0, int((end - excursion.started_at).total_seconds()))


def overlapping(db: Session, device_id: int, metric: Metric, start: datetime, end: datetime) -> bool:
    return bool(db.execute(select(Excursion.id).where(
        Excursion.device_id == device_id, Excursion.metric == metric,
        Excursion.started_at <= end, or_(Excursion.ended_at.is_(None), Excursion.ended_at >= start),
    )).first())


# --- user workflow ----------------------------------------------------------------------------------

def get_excursion(db: Session, excursion_id: int) -> Excursion:
    excursion = db.get(Excursion, excursion_id)
    if excursion is None:
        raise NotFoundError("excursion not found")
    return excursion


def _snapshot(e: Excursion) -> dict[str, object]:
    return audit.snapshot(e, WORKFLOW_FIELDS)


def _require_status(e: Excursion, allowed: set[ExcursionStatus], action: str) -> None:
    if e.status not in allowed:
        raise BusinessRuleError(f"cannot {action}: excursion is '{e.status.value}'")


def acknowledge(db: Session, actor: Actor, excursion_id: int, note: str | None) -> Excursion:
    e = get_excursion(db, excursion_id)
    _require_status(e, {ExcursionStatus.OPEN}, "acknowledge")
    now = utcnow()
    e.status = ExcursionStatus.ACKNOWLEDGED
    e.acknowledged_by_id = actor.user_id
    e.acknowledged_at = now
    e.acknowledgement_note = note
    for alert in db.execute(select(Alert).where(Alert.excursion_id == e.id, Alert.status == AlertStatus.OPEN)).scalars():
        alert.status = AlertStatus.ACKNOWLEDGED
        alert.acknowledged_by_id = actor.user_id
        alert.acknowledged_at = now
        alert.acknowledgement_note = f"Acknowledged via excursion {e.code}"
        audit.record(db, actor, "alert.acknowledged", "alert", alert.id, entity_label=alert.code,
                     previous={"status": "open"}, new={"status": "acknowledged", "via_excursion": e.code})
    audit.record(db, actor, "excursion.acknowledged", "excursion", e.id, entity_label=e.code,
                 previous={"status": "open"}, new={"status": "acknowledged", "note": note})
    db.commit()
    return e


def record_investigation(db: Session, actor: Actor, excursion_id: int, root_cause: str,
                         investigation_notes: str | None) -> Excursion:
    e = get_excursion(db, excursion_id)
    _require_status(e, {ExcursionStatus.ACKNOWLEDGED, ExcursionStatus.UNDER_INVESTIGATION},
                    "record an investigation (acknowledge it first)")
    before = _snapshot(e)
    e.root_cause = root_cause.strip()
    e.investigation_notes = investigation_notes
    e.investigated_by_id = actor.user_id
    e.investigated_at = utcnow()
    e.status = ExcursionStatus.UNDER_INVESTIGATION
    previous, new = audit.changed_fields(before, _snapshot(e))
    audit.record(db, actor, "excursion.investigation_recorded", "excursion", e.id, entity_label=e.code,
                 previous=previous, new=new)
    db.commit()
    return e


def add_corrective_action(db: Session, actor: Actor, excursion_id: int, *, action_type: CorrectiveActionType,
                          description: str, assigned_to_id: int | None, due_date: date | None) -> CorrectiveAction:
    e = get_excursion(db, excursion_id)
    _require_status(e, {ExcursionStatus.ACKNOWLEDGED, ExcursionStatus.UNDER_INVESTIGATION},
                    "add corrective actions")
    if assigned_to_id is not None:
        user = db.get(User, assigned_to_id)
        if user is None or not user.is_active:
            raise BusinessRuleError("assignee must be an active user")
    action = CorrectiveAction(excursion_id=e.id, action_type=action_type, description=description.strip(),
                              assigned_to_id=assigned_to_id, due_date=due_date, created_by_id=actor.user_id)
    db.add(action)
    db.flush()
    audit.record(db, actor, "excursion.corrective_action_added", "excursion", e.id, entity_label=e.code, new={
        "corrective_action_id": action.id, "action_type": action_type.value, "description": action.description,
        "assigned_to_id": assigned_to_id, "due_date": due_date})
    db.commit()
    return action


def update_corrective_action(db: Session, actor: Actor, action_id: int, status: CorrectiveActionStatus,
                             notes: str | None) -> CorrectiveAction:
    action = db.get(CorrectiveAction, action_id)
    if action is None:
        raise NotFoundError("corrective action not found")
    e = action.excursion
    if e.status == ExcursionStatus.CLOSED:
        raise BusinessRuleError("excursion is closed")
    if action.status != CorrectiveActionStatus.OPEN:
        raise BusinessRuleError(f"corrective action is already {action.status.value}")
    if status == CorrectiveActionStatus.OPEN:
        raise BusinessRuleError("invalid status change")
    if not notes or len(notes.strip()) < 3:
        raise BusinessRuleError("completion/cancellation notes are required")
    action.status = status
    action.completion_notes = notes
    action.completed_at = utcnow()
    action.completed_by_id = actor.user_id
    audit.record(db, actor, f"excursion.corrective_action_{status.value}", "excursion", e.id, entity_label=e.code,
                 previous={"corrective_action_id": action.id, "status": "open"},
                 new={"corrective_action_id": action.id, "status": status.value, "notes": notes})
    db.commit()
    return action


def resolve(db: Session, actor: Actor, excursion_id: int, summary: str) -> Excursion:
    """Operator declares the investigation complete and submits it for quality review."""
    e = get_excursion(db, excursion_id)
    _require_status(e, {ExcursionStatus.UNDER_INVESTIGATION}, "submit for quality review")
    if e.condition_status != ConditionStatus.RECOVERED:
        raise BusinessRuleError("the environmental condition has not recovered yet")
    if not e.root_cause:
        raise BusinessRuleError("a root cause must be recorded")
    if not any(a.status != CorrectiveActionStatus.CANCELLED for a in e.corrective_actions):
        raise BusinessRuleError("at least one corrective action must be recorded")
    before = _snapshot(e)
    e.status = ExcursionStatus.RESOLVED
    e.resolution_summary = summary.strip()
    e.resolved_by_id = actor.user_id
    e.resolved_at = utcnow()
    previous, new = audit.changed_fields(before, _snapshot(e))
    audit.record(db, actor, "excursion.resolved", "excursion", e.id, entity_label=e.code, previous=previous, new=new)
    db.commit()
    return e


def _require_quality_manager(db: Session, actor: Actor) -> None:
    # Defence in depth on top of the route permission: the role itself must be quality manager.
    user = db.get(User, actor.user_id) if actor.user_id else None
    if user is None or user.role.name != RoleName.QUALITY_MANAGER:
        raise BusinessRuleError("only a Quality Manager may record quality decisions or close excursions")


def record_quality_decision(db: Session, actor: Actor, excursion_id: int, decision: QualityDecision,
                            justification: str) -> Excursion:
    _require_quality_manager(db, actor)
    e = get_excursion(db, excursion_id)
    _require_status(e, {ExcursionStatus.RESOLVED}, "record a quality decision")
    if len(justification.strip()) < 10:
        raise BusinessRuleError("a justification of at least 10 characters is required")
    before = _snapshot(e)
    e.quality_decision = decision
    e.quality_justification = justification.strip()
    e.quality_reviewed_by_id = actor.user_id
    e.quality_reviewed_at = utcnow()
    previous, new = audit.changed_fields(before, _snapshot(e))
    audit.record(db, actor, "excursion.quality_decision_recorded", "excursion", e.id, entity_label=e.code,
                 previous=previous, new=new)
    db.commit()
    return e


def return_to_investigation(db: Session, actor: Actor, excursion_id: int, reason: str) -> Excursion:
    _require_quality_manager(db, actor)
    e = get_excursion(db, excursion_id)
    _require_status(e, {ExcursionStatus.RESOLVED}, "return to investigation")
    e.status = ExcursionStatus.UNDER_INVESTIGATION
    audit.record(db, actor, "excursion.returned_to_investigation", "excursion", e.id, entity_label=e.code,
                 previous={"status": "resolved"}, new={"status": "under_investigation"}, reason=reason)
    db.commit()
    return e


def close(db: Session, actor: Actor, excursion_id: int, closure_notes: str | None) -> Excursion:
    _require_quality_manager(db, actor)
    e = get_excursion(db, excursion_id)
    _require_status(e, {ExcursionStatus.RESOLVED}, "close")
    if e.quality_decision is None:
        raise BusinessRuleError("a quality decision must be recorded before closing")
    if e.condition_status != ConditionStatus.RECOVERED:
        raise BusinessRuleError("the environmental condition has not recovered")
    before = _snapshot(e)
    e.status = ExcursionStatus.CLOSED
    e.closed_by_id = actor.user_id
    e.closed_at = utcnow()
    e.closure_notes = closure_notes
    from app.services.alerts import resolve_for_excursion

    resolve_for_excursion(db, actor, e)
    previous, new = audit.changed_fields(before, _snapshot(e))
    audit.record(db, actor, "excursion.closed", "excursion", e.id, entity_label=e.code, previous=previous, new=new)
    db.commit()
    return e


# --- queries ------------------------------------------------------------------------------------------

@dataclass
class ExcursionFilter:
    status: list[ExcursionStatus] | None = None
    condition: ConditionStatus | None = None
    metric: Metric | None = None
    device_id: int | None = None
    site_id: int | None = None
    area_id: int | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None


def search(db: Session, f: ExcursionFilter, limit: int = 100, offset: int = 0) -> tuple[list[Excursion], int]:
    stmt = select(Excursion)
    if f.status:
        stmt = stmt.where(Excursion.status.in_(f.status))
    if f.condition:
        stmt = stmt.where(Excursion.condition_status == f.condition)
    if f.metric:
        stmt = stmt.where(Excursion.metric == f.metric)
    if f.device_id:
        stmt = stmt.where(Excursion.device_id == f.device_id)
    if f.site_id:
        stmt = stmt.where(Excursion.site_id == f.site_id)
    if f.area_id:
        stmt = stmt.where(Excursion.area_id == f.area_id)
    if f.date_from:
        stmt = stmt.where(or_(Excursion.ended_at.is_(None), Excursion.ended_at >= f.date_from))
    if f.date_to:
        stmt = stmt.where(Excursion.started_at < f.date_to)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Excursion.started_at.desc()).limit(limit).offset(offset)).unique().scalars()
    return list(rows), total


def timeline(db: Session, excursion: Excursion) -> list[AuditEvent]:
    alert_ids = [str(a) for a in db.execute(select(Alert.id).where(Alert.excursion_id == excursion.id)).scalars()]
    return list(db.execute(
        select(AuditEvent).where(or_(
            and_(AuditEvent.entity_type == "excursion", AuditEvent.entity_id == str(excursion.id)),
            and_(AuditEvent.entity_type == "alert", AuditEvent.entity_id.in_(alert_ids or ["-"])),
        )).order_by(AuditEvent.id)
    ).scalars())
