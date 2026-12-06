"""Monitoring profile configuration (versioned)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import profile_out
from app.database.session import get_db
from app.models.profile import ProfileAssignment
from app.schemas.profiles import ProfileCreateIn, ProfileOut, ProfileUpdateIn, ProfileVersionIn, ProfileVersionOut
from app.security.dependencies import Principal, require
from app.security.permissions import P
from app.services import profiles as profile_service

router = APIRouter(prefix="/profiles", tags=["monitoring profiles"])
VIEW = require(P.MONITORING_VIEW)
MANAGE = require(P.PROFILE_MANAGE)


def _assigned_counts(db: Session) -> dict[int, int]:
    return dict(db.execute(
        select(ProfileAssignment.profile_id, func.count())
        .where(ProfileAssignment.effective_to.is_(None)).group_by(ProfileAssignment.profile_id)
    ).all())


@router.get("", response_model=list[ProfileOut])
def list_profiles(_: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> list[ProfileOut]:
    counts = _assigned_counts(db)
    return [profile_out(db, p, counts.get(p.id, 0)) for p in profile_service.list_profiles(db)]


@router.post("", response_model=ProfileOut, status_code=201)
def create_profile(body: ProfileCreateIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    profile = profile_service.create_profile(
        db, p.actor, name=body.name, description=body.description, limits=body.limits.model_dump(),
        reason=body.reason, effective_from=body.effective_from,
    )
    return profile_out(db, profile)


@router.get("/{profile_id}", response_model=ProfileOut)
def get_profile(profile_id: int, _: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    return profile_out(db, profile_service.get_profile(db, profile_id), _assigned_counts(db).get(profile_id, 0))


@router.patch("/{profile_id}", response_model=ProfileOut)
def update_profile(profile_id: int, body: ProfileUpdateIn, p: Principal = Depends(MANAGE),
                   db: Session = Depends(get_db)):
    profile = profile_service.update_profile_meta(db, p.actor, profile_id, description=body.description,
                                                  is_active=body.is_active, reason=body.reason)
    return profile_out(db, profile)


@router.get("/{profile_id}/versions", response_model=list[ProfileVersionOut])
def list_versions(profile_id: int, _: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> list:
    return list(reversed(profile_service.get_profile(db, profile_id).versions))


@router.post("/{profile_id}/versions", response_model=ProfileVersionOut, status_code=201)
def add_version(profile_id: int, body: ProfileVersionIn, p: Principal = Depends(MANAGE),
                db: Session = Depends(get_db)):
    return profile_service.add_version(db, p.actor, profile_id, body.limits.model_dump(), body.reason,
                                       body.effective_from)
