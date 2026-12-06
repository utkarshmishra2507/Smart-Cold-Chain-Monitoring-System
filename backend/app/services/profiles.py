"""Versioned monitoring profiles and their assignment to monitored areas.

Limits are never edited in place: each change creates a new immutable version with an
effective time and a reason, so the limits that applied to any historical reading can be
reconstructed (each reading also stores the version id it was evaluated with).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.timeutil import utcnow
from app.models.profile import MonitoringProfile, MonitoringProfileVersion, ProfileAssignment
from app.services import audit
from app.services.audit import Actor
from app.services.sites import get_area

VERSION_FIELDS = (
    "version", "temp_min_c", "temp_max_c", "humidity_min_rh", "humidity_max_rh", "excursion_delay_seconds",
    "recovery_delay_seconds", "temp_hysteresis_c", "humidity_hysteresis_rh", "measurement_interval_seconds",
    "door_open_alert_seconds", "effective_from",
)
LIMIT_FIELDS = VERSION_FIELDS[1:-1]
BACKDATE_TOLERANCE = timedelta(minutes=5)


def validate_limits(values: dict[str, Any]) -> None:
    tmin, tmax = values["temp_min_c"], values["temp_max_c"]
    if tmin >= tmax:
        raise BusinessRuleError("minimum temperature must be lower than maximum temperature")
    hmin, hmax = values.get("humidity_min_rh"), values.get("humidity_max_rh")
    for h in (hmin, hmax):
        if h is not None and not 0 <= h <= 100:
            raise BusinessRuleError("humidity limits must be between 0 and 100 %RH")
    if hmin is not None and hmax is not None and hmin >= hmax:
        raise BusinessRuleError("minimum humidity must be lower than maximum humidity")
    if values["excursion_delay_seconds"] < 0 or values["recovery_delay_seconds"] < 0:
        raise BusinessRuleError("delays cannot be negative")
    hyst = values.get("temp_hysteresis_c", 0.3)
    if hyst < 0 or hyst >= (tmax - tmin) / 2:
        raise BusinessRuleError("temperature hysteresis must be ≥ 0 and smaller than half the permitted range")
    hhyst = values.get("humidity_hysteresis_rh", 2.0)
    if hhyst < 0:
        raise BusinessRuleError("humidity hysteresis cannot be negative")
    if hmin is not None and hmax is not None and hhyst >= (hmax - hmin) / 2:
        raise BusinessRuleError("humidity hysteresis must be smaller than half the permitted humidity range")
    if values["measurement_interval_seconds"] < 5:
        raise BusinessRuleError("measurement interval must be at least 5 seconds")
    door = values.get("door_open_alert_seconds")
    if door is not None and door < 10:
        raise BusinessRuleError("door-open alert delay must be at least 10 seconds")


def list_profiles(db: Session) -> list[MonitoringProfile]:
    return list(db.execute(select(MonitoringProfile).order_by(MonitoringProfile.name)).scalars())


def get_profile(db: Session, profile_id: int) -> MonitoringProfile:
    profile = db.get(MonitoringProfile, profile_id)
    if profile is None:
        raise NotFoundError("monitoring profile not found")
    return profile


def latest_version(db: Session, profile_id: int) -> MonitoringProfileVersion | None:
    return db.execute(
        select(MonitoringProfileVersion)
        .where(MonitoringProfileVersion.profile_id == profile_id)
        .order_by(MonitoringProfileVersion.version.desc())
        .limit(1)
    ).scalar_one_or_none()


def version_effective_at(db: Session, profile_id: int, at: datetime) -> MonitoringProfileVersion | None:
    return db.execute(
        select(MonitoringProfileVersion)
        .where(MonitoringProfileVersion.profile_id == profile_id, MonitoringProfileVersion.effective_from <= at)
        .order_by(MonitoringProfileVersion.effective_from.desc(), MonitoringProfileVersion.version.desc())
        .limit(1)
    ).scalar_one_or_none()


def create_profile(
    db: Session, actor: Actor, *, name: str, description: str | None, limits: dict[str, Any], reason: str,
    effective_from: datetime | None = None,
) -> MonitoringProfile:
    name = name.strip()
    if db.execute(select(MonitoringProfile.id).where(func.lower(MonitoringProfile.name) == name.lower())).first():
        raise ConflictError("a profile with this name already exists")
    validate_limits(limits)
    profile = MonitoringProfile(name=name, description=description, created_by_id=actor.user_id)
    db.add(profile)
    db.flush()
    version = MonitoringProfileVersion(
        profile_id=profile.id, version=1, effective_from=effective_from or utcnow(), reason=reason,
        created_by_id=actor.user_id, **{k: limits.get(k) for k in LIMIT_FIELDS if k in limits},
    )
    db.add(version)
    db.flush()
    audit.record(db, actor, "profile.created", "monitoring_profile", profile.id, entity_label=profile.name,
                 new={"name": profile.name, **audit.snapshot(version, VERSION_FIELDS)}, reason=reason)
    db.commit()
    return profile


def add_version(
    db: Session, actor: Actor, profile_id: int, limits: dict[str, Any], reason: str,
    effective_from: datetime | None = None,
) -> MonitoringProfileVersion:
    if not reason or len(reason.strip()) < 3:
        raise BusinessRuleError("a reason for the change is required")
    profile = get_profile(db, profile_id)
    validate_limits(limits)
    now = utcnow()
    effective = effective_from or now
    if effective < now - BACKDATE_TOLERANCE:
        raise BusinessRuleError("a new version cannot be back-dated; historical limits are preserved")
    previous = latest_version(db, profile.id)
    if previous and effective < previous.effective_from:
        raise BusinessRuleError("effective time must not precede the latest version's effective time")
    version = MonitoringProfileVersion(
        profile_id=profile.id,
        version=(previous.version + 1) if previous else 1,
        effective_from=effective,
        reason=reason.strip(),
        created_by_id=actor.user_id,
        **{k: limits.get(k) for k in LIMIT_FIELDS if k in limits},
    )
    db.add(version)
    db.flush()
    audit.record(
        db, actor, "profile.version_created", "monitoring_profile", profile.id, entity_label=profile.name,
        previous=audit.snapshot(previous, VERSION_FIELDS) if previous else None,
        new=audit.snapshot(version, VERSION_FIELDS), reason=reason,
    )
    db.commit()
    return version


def update_profile_meta(
    db: Session, actor: Actor, profile_id: int, *, description: str | None = None, is_active: bool | None = None,
    reason: str | None = None,
) -> MonitoringProfile:
    profile = get_profile(db, profile_id)
    before = audit.snapshot(profile, ("description", "is_active"))
    if description is not None:
        profile.description = description
    if is_active is not None:
        if is_active is False and db.execute(
            select(ProfileAssignment.id).where(ProfileAssignment.profile_id == profile.id,
                                               ProfileAssignment.effective_to.is_(None))
        ).first():
            raise BusinessRuleError("profile is assigned to monitored areas; reassign them first")
        profile.is_active = is_active
    previous, new = audit.changed_fields(before, audit.snapshot(profile, ("description", "is_active")))
    if new:
        audit.record(db, actor, "profile.updated", "monitoring_profile", profile.id, entity_label=profile.name,
                     previous=previous, new=new, reason=reason)
    db.commit()
    return profile


# --- assignments ---------------------------------------------------------------------------

def current_assignment(db: Session, area_id: int, at: datetime | None = None) -> ProfileAssignment | None:
    at = at or utcnow()
    return db.execute(
        select(ProfileAssignment)
        .where(
            ProfileAssignment.area_id == area_id,
            ProfileAssignment.effective_from <= at,
            or_(ProfileAssignment.effective_to.is_(None), ProfileAssignment.effective_to > at),
        )
        .order_by(ProfileAssignment.effective_from.desc())
        .limit(1)
    ).scalar_one_or_none()


def assignment_history(db: Session, area_id: int) -> list[ProfileAssignment]:
    return list(
        db.execute(
            select(ProfileAssignment).where(ProfileAssignment.area_id == area_id)
            .order_by(ProfileAssignment.effective_from.desc())
        ).scalars()
    )


def assign_profile(
    db: Session, actor: Actor, area_id: int, profile_id: int, reason: str, effective_from: datetime | None = None
) -> ProfileAssignment:
    area = get_area(db, area_id)
    profile = get_profile(db, profile_id)
    if not profile.is_active:
        raise BusinessRuleError("profile is inactive")
    now = utcnow()
    effective = effective_from or now
    if effective < now - BACKDATE_TOLERANCE:
        raise BusinessRuleError("an assignment cannot be back-dated")
    open_assignment = db.execute(
        select(ProfileAssignment).where(ProfileAssignment.area_id == area.id, ProfileAssignment.effective_to.is_(None))
    ).scalar_one_or_none()
    previous = None
    if open_assignment:
        if open_assignment.profile_id == profile.id:
            raise BusinessRuleError("this profile is already assigned to the area")
        if effective <= open_assignment.effective_from:
            raise BusinessRuleError("effective time must be after the current assignment's start")
        open_assignment.effective_to = effective
        previous = {"profile_id": open_assignment.profile_id, "profile_name": open_assignment.profile.name}
        db.flush()
    assignment = ProfileAssignment(area_id=area.id, profile_id=profile.id, effective_from=effective,
                                   reason=reason.strip(), assigned_by_id=actor.user_id)
    db.add(assignment)
    db.flush()
    audit.record(db, actor, "profile.assigned", "monitored_area", area.id, entity_label=area.code,
                 previous=previous,
                 new={"profile_id": profile.id, "profile_name": profile.name, "effective_from": effective},
                 reason=reason)
    db.commit()
    return assignment


def version_for_area(db: Session, area_id: int | None, at: datetime) -> MonitoringProfileVersion | None:
    """Profile version that governs ``area_id`` at time ``at`` (used by the rules engine)."""
    if area_id is None:
        return None
    return db.execute(
        select(MonitoringProfileVersion)
        .join(ProfileAssignment, and_(
            ProfileAssignment.profile_id == MonitoringProfileVersion.profile_id,
            ProfileAssignment.area_id == area_id,
            ProfileAssignment.effective_from <= at,
            or_(ProfileAssignment.effective_to.is_(None), ProfileAssignment.effective_to > at),
        ))
        .where(MonitoringProfileVersion.effective_from <= at)
        .order_by(MonitoringProfileVersion.effective_from.desc(), MonitoringProfileVersion.version.desc())
        .limit(1)
    ).scalar_one_or_none()
