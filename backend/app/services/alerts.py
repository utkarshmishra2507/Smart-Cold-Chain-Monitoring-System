"""Alert lifecycle: raise (with de-duplication), clear, acknowledge, assign, resolve, escalate."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, NotFoundError
from app.core.timeutil import utcnow
from app.models.alert import Alert
from app.models.device import Device
from app.models.enums import AlertCategory, AlertSeverity, AlertStatus, RoleName
from app.models.excursion import Excursion
from app.models.user import User
from app.services import audit, notifications, system_settings
from app.services.audit import Actor

SYSTEM = Actor.system("rules-engine")


def device_dedup_key(device_id: int, category: AlertCategory) -> str:
    return f"device:{device_id}:{category.value}"


def find_open(db: Session, dedup_key: str) -> Alert | None:
    return db.execute(
        select(Alert).where(Alert.dedup_key == dedup_key, Alert.status != AlertStatus.RESOLVED)
    ).scalar_one_or_none()


def raise_alert(
    db: Session,
    *,
    device: Device,
    category: AlertCategory,
    severity: AlertSeverity,
    title: str,
    description: str,
    measured_value: float | None = None,
    threshold_value: float | None = None,
    unit: str | None = None,
    excursion: Excursion | None = None,
    dedup_key: str | None = None,
    detected_at: datetime | None = None,
    notify: bool = True,
) -> tuple[Alert, bool]:
    """Create an alert, or refresh the existing unresolved one for the same condition."""
    now = utcnow()
    key = dedup_key or device_dedup_key(device.id, category)
    existing = find_open(db, key)
    if existing is not None:
        reactivated = not existing.is_active
        existing.last_occurred_at = now
        existing.measured_value = measured_value if measured_value is not None else existing.measured_value
        if reactivated:
            existing.is_active = True
            existing.cleared_at = None
            existing.occurrence_count += 1
            audit.record(db, SYSTEM, "alert.recurred", "alert", existing.id, entity_label=existing.code,
                         new={"occurrence_count": existing.occurrence_count})
            if notify and existing.severity == AlertSeverity.CRITICAL:
                notifications.notify(db, existing, prefix="RECURRED: ")
        db.flush()
        return existing, False

    area = device.area
    alert = Alert(
        device_id=device.id,
        area_id=area.id if area else None,
        site_id=area.facility.site_id if area else None,
        excursion_id=excursion.id if excursion else None,
        category=category,
        severity=severity,
        status=AlertStatus.OPEN,
        is_active=True,
        is_simulated=device.is_simulated,
        title=title,
        description=description,
        measured_value=measured_value,
        threshold_value=threshold_value,
        unit=unit,
        dedup_key=key,
        detected_at=detected_at or now,
        last_occurred_at=now,
    )
    db.add(alert)
    db.flush()
    audit.record(db, SYSTEM, "alert.raised", "alert", alert.id, entity_label=alert.code, new={
        "category": category.value, "severity": severity.value, "device": device.device_uid,
        "measured_value": measured_value, "threshold_value": threshold_value, "excursion_id": alert.excursion_id,
    })
    if notify:
        notifications.notify(db, alert)
    return alert, True


def clear_condition(db: Session, dedup_key: str, cleared_at: datetime | None = None) -> Alert | None:
    """Mark the underlying condition as no longer present. Info alerts auto-resolve."""
    alert = find_open(db, dedup_key)
    if alert is None or not alert.is_active:
        return alert
    alert.is_active = False
    alert.cleared_at = cleared_at or utcnow()
    if alert.severity == AlertSeverity.INFO:
        alert.status = AlertStatus.RESOLVED
        alert.resolved_at = alert.cleared_at
        alert.resolution_notes = "Condition cleared automatically (information alert)."
    audit.record(db, SYSTEM, "alert.cleared", "alert", alert.id, entity_label=alert.code,
                 new={"cleared_at": alert.cleared_at, "status": alert.status.value})
    db.flush()
    return alert


# --- user actions ------------------------------------------------------------------------------

def get_alert(db: Session, alert_id: int) -> Alert:
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise NotFoundError("alert not found")
    return alert


def acknowledge(db: Session, actor: Actor, alert_id: int, note: str | None) -> Alert:
    alert = get_alert(db, alert_id)
    if alert.status != AlertStatus.OPEN:
        raise BusinessRuleError(f"alert is already {alert.status.value}")
    alert.status = AlertStatus.ACKNOWLEDGED
    alert.acknowledged_by_id = actor.user_id
    alert.acknowledged_at = utcnow()
    alert.acknowledgement_note = note
    audit.record(db, actor, "alert.acknowledged", "alert", alert.id, entity_label=alert.code,
                 previous={"status": "open"}, new={"status": "acknowledged", "note": note})
    db.commit()
    return alert


def assign(db: Session, actor: Actor, alert_id: int, user_id: int | None) -> Alert:
    alert = get_alert(db, alert_id)
    if alert.status == AlertStatus.RESOLVED:
        raise BusinessRuleError("alert is resolved")
    previous = alert.assigned_to_id
    if user_id is not None:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            raise BusinessRuleError("assignee must be an active user")
        if user.role.name == RoleName.VIEWER:
            raise BusinessRuleError("alerts cannot be assigned to read-only users")
    alert.assigned_to_id = user_id
    alert.assigned_at = utcnow() if user_id else None
    audit.record(db, actor, "alert.assigned", "alert", alert.id, entity_label=alert.code,
                 previous={"assigned_to_id": previous}, new={"assigned_to_id": user_id})
    db.commit()
    return alert


def resolve(db: Session, actor: Actor, alert_id: int, notes: str) -> Alert:
    alert = get_alert(db, alert_id)
    if alert.status == AlertStatus.RESOLVED:
        raise BusinessRuleError("alert is already resolved")
    if alert.is_active:
        raise BusinessRuleError("the alert condition is still active; it can be resolved once it has cleared")
    if alert.excursion_id is not None:
        raise BusinessRuleError("excursion alerts are resolved through the excursion investigation workflow")
    previous = alert.status.value
    if alert.status == AlertStatus.OPEN:  # resolving implies acknowledgement
        alert.acknowledged_by_id = actor.user_id
        alert.acknowledged_at = utcnow()
    alert.status = AlertStatus.RESOLVED
    alert.resolved_by_id = actor.user_id
    alert.resolved_at = utcnow()
    alert.resolution_notes = notes
    audit.record(db, actor, "alert.resolved", "alert", alert.id, entity_label=alert.code,
                 previous={"status": previous}, new={"status": "resolved", "resolution_notes": notes})
    db.commit()
    return alert


def resolve_for_excursion(db: Session, actor: Actor, excursion: Excursion) -> None:
    for alert in db.execute(select(Alert).where(Alert.excursion_id == excursion.id,
                                                Alert.status != AlertStatus.RESOLVED)).scalars():
        alert.status = AlertStatus.RESOLVED
        alert.resolved_by_id = actor.user_id
        alert.resolved_at = utcnow()
        alert.resolution_notes = f"Resolved by closure of excursion {excursion.code}"
        audit.record(db, actor, "alert.resolved", "alert", alert.id, entity_label=alert.code,
                     new={"status": "resolved", "via_excursion": excursion.code})


def escalate_overdue(db: Session, now: datetime | None = None) -> int:
    """Escalate critical alerts that stayed unacknowledged longer than the configured time."""
    now = now or utcnow()
    minutes = system_settings.get(db, "alert_escalation_minutes")
    overdue = db.execute(select(Alert).where(
        Alert.status == AlertStatus.OPEN, Alert.severity == AlertSeverity.CRITICAL, Alert.escalation_level == 0,
        Alert.detected_at < now - timedelta(minutes=minutes))).scalars().all()
    for alert in overdue:
        alert.escalation_level = 1
        alert.escalated_at = now
        audit.record(db, Actor.system("escalation"), "alert.escalated", "alert", alert.id, entity_label=alert.code,
                     new={"escalation_level": 1, "unacknowledged_minutes": minutes})
        notifications.notify(db, alert, roles=(RoleName.QUALITY_MANAGER, RoleName.ADMIN),
                             prefix=f"ESCALATED (unacknowledged > {minutes} min): ")
    db.commit()
    return len(overdue)


@dataclass
class AlertFilter:
    status: list[AlertStatus] | None = None
    severity: AlertSeverity | None = None
    category: AlertCategory | None = None
    device_id: int | None = None
    site_id: int | None = None
    area_id: int | None = None
    excursion_id: int | None = None
    active_only: bool = False
    date_from: datetime | None = None
    date_to: datetime | None = None


def search(db: Session, f: AlertFilter, limit: int = 100, offset: int = 0) -> tuple[list[Alert], int]:
    stmt = select(Alert)
    if f.status:
        stmt = stmt.where(Alert.status.in_(f.status))
    if f.severity:
        stmt = stmt.where(Alert.severity == f.severity)
    if f.category:
        stmt = stmt.where(Alert.category == f.category)
    if f.device_id:
        stmt = stmt.where(Alert.device_id == f.device_id)
    if f.site_id:
        stmt = stmt.where(Alert.site_id == f.site_id)
    if f.area_id:
        stmt = stmt.where(Alert.area_id == f.area_id)
    if f.excursion_id:
        stmt = stmt.where(Alert.excursion_id == f.excursion_id)
    if f.active_only:
        stmt = stmt.where(Alert.is_active.is_(True))
    if f.date_from:
        stmt = stmt.where(Alert.detected_at >= f.date_from)
    if f.date_to:
        stmt = stmt.where(Alert.detected_at < f.date_to)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    severity_rank = func.array_position(["critical", "warning", "info"], Alert.severity)
    rows = db.execute(
        stmt.order_by((Alert.status == AlertStatus.RESOLVED).asc(), severity_rank, Alert.detected_at.desc())
        .limit(limit).offset(offset)
    ).unique().scalars().all()
    return list(rows), total
