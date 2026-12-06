"""User management endpoints (administrators)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.errors import PermissionDeniedError
from app.database.session import get_db
from app.models.enums import RoleName
from app.schemas.common import ReasonIn
from app.schemas.users import AssigneeOut, PasswordResetIn, RoleOut, UserCreateIn, UserOut, UserUpdateIn
from app.security.dependencies import Principal, get_principal, require
from app.security.permissions import P
from app.services import users as user_service

router = APIRouter(tags=["users"])


@router.get("/roles", response_model=list[RoleOut])
def list_roles(_: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list:
    return user_service.list_roles(db)


@router.get("/users/assignable", response_model=list[AssigneeOut])
def assignable_users(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[AssigneeOut]:
    """Minimal directory (no e-mail or account details) for assigning alerts and corrective actions."""
    if not (p.has(P.ALERT_ACKNOWLEDGE) or p.has(P.EXCURSION_INVESTIGATE)):
        raise PermissionDeniedError("not allowed to assign work")
    return [AssigneeOut(id=u.id, username=u.username, full_name=u.full_name, role=str(u.role.name))
            for u in user_service.list_users(db) if u.is_active and u.role.name != RoleName.VIEWER]


@router.get("/users", response_model=list[UserOut])
def list_users(_: Principal = Depends(require(P.USER_MANAGE)), db: Session = Depends(get_db)) -> list:
    return user_service.list_users(db)


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    body: UserCreateIn, principal: Principal = Depends(require(P.USER_MANAGE)), db: Session = Depends(get_db)
):
    return user_service.create_user(
        db,
        principal.actor,
        username=body.username,
        full_name=body.full_name,
        password=body.password,
        role=body.role.value,
        email=str(body.email) if body.email else None,
        must_change_password=body.must_change_password,
    )


@router.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: int, _: Principal = Depends(require(P.USER_MANAGE)), db: Session = Depends(get_db)):
    return user_service.get_user(db, user_id)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    body: UserUpdateIn,
    principal: Principal = Depends(require(P.USER_MANAGE)),
    db: Session = Depends(get_db),
):
    return user_service.update_user(
        db,
        principal.actor,
        user_id,
        full_name=body.full_name,
        email=str(body.email) if body.email else None,
        role=body.role.value if body.role else None,
        reason=body.reason,
    )


@router.post("/users/{user_id}/deactivate", response_model=UserOut)
def deactivate_user(
    user_id: int, body: ReasonIn, principal: Principal = Depends(require(P.USER_MANAGE)), db: Session = Depends(get_db)
):
    return user_service.set_active(db, principal.actor, user_id, False, body.reason)


@router.post("/users/{user_id}/activate", response_model=UserOut)
def activate_user(
    user_id: int, body: ReasonIn, principal: Principal = Depends(require(P.USER_MANAGE)), db: Session = Depends(get_db)
):
    return user_service.set_active(db, principal.actor, user_id, True, body.reason)


@router.post("/users/{user_id}/reset-password", response_model=UserOut)
def reset_password(
    user_id: int,
    body: PasswordResetIn,
    principal: Principal = Depends(require(P.USER_MANAGE)),
    db: Session = Depends(get_db),
):
    return user_service.reset_password(db, principal.actor, user_id, body.new_password, body.reason)
