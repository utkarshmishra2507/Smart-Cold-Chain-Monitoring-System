"""User administration."""

from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.timeutil import utcnow
from app.models.enums import RoleName
from app.models.user import Role, User
from app.security.passwords import hash_secret, validate_password_policy
from app.services import audit
from app.services.audit import Actor
from app.services.auth import revoke_all_sessions

USERNAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{2,63}$")
USER_AUDIT_FIELDS = ("username", "email", "full_name", "role_name", "is_active", "must_change_password")


def _snapshot(user: User) -> dict[str, object]:
    return {
        "username": user.username,
        "email": user.email,
        "full_name": user.full_name,
        "role_name": user.role.name if user.role else None,
        "is_active": user.is_active,
        "must_change_password": user.must_change_password,
    }


def _check_password(password: str, username: str) -> None:
    problems = validate_password_policy(password, username=username, min_length=get_settings().password_min_length)
    if problems:
        raise BusinessRuleError("Password " + "; ".join(problems), code="password_policy")


def get_role(db: Session, name: str) -> Role:
    role = db.execute(select(Role).where(Role.name == name)).scalar_one_or_none()
    if role is None:
        raise BusinessRuleError(f"unknown role '{name}'")
    return role


def list_roles(db: Session) -> list[Role]:
    return list(db.execute(select(Role).order_by(Role.id)).scalars())


def list_users(db: Session) -> list[User]:
    return list(db.execute(select(User).order_by(User.username)).scalars())


def get_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError("user not found")
    return user


def _ensure_unique(db: Session, username: str | None, email: str | None, exclude_id: int | None = None) -> None:
    if username:
        q = select(User.id).where(func.lower(User.username) == username.lower())
        if exclude_id:
            q = q.where(User.id != exclude_id)
        if db.execute(q).first():
            raise ConflictError("username already exists")
    if email:
        q = select(User.id).where(func.lower(User.email) == email.lower())
        if exclude_id:
            q = q.where(User.id != exclude_id)
        if db.execute(q).first():
            raise ConflictError("email already in use")


def create_user(
    db: Session,
    actor: Actor,
    *,
    username: str,
    full_name: str,
    password: str,
    role: str,
    email: str | None = None,
    must_change_password: bool = True,
) -> User:
    username = username.strip()
    if not USERNAME_RE.match(username):
        raise BusinessRuleError("username must be 3-64 characters: letters, digits, '.', '_' or '-'")
    _ensure_unique(db, username, email)
    _check_password(password, username)
    user = User(
        username=username,
        email=email.lower() if email else None,
        full_name=full_name.strip(),
        password_hash=hash_secret(password),
        role=get_role(db, role),
        must_change_password=must_change_password,
        password_changed_at=utcnow(),
        created_by_id=actor.user_id,
    )
    db.add(user)
    db.flush()
    audit.record(db, actor, "user.created", "user", user.id, entity_label=user.username, new=_snapshot(user))
    db.commit()
    return user


def _active_admin_count(db: Session) -> int:
    return db.execute(
        select(func.count()).select_from(User).join(Role).where(Role.name == RoleName.ADMIN, User.is_active.is_(True))
    ).scalar_one()


def update_user(
    db: Session,
    actor: Actor,
    user_id: int,
    *,
    full_name: str | None = None,
    email: str | None = None,
    role: str | None = None,
    reason: str | None = None,
) -> User:
    user = get_user(db, user_id)
    before = _snapshot(user)
    if email is not None and email != user.email:
        _ensure_unique(db, None, email, exclude_id=user.id)
        user.email = email.lower() or None
    if full_name is not None:
        user.full_name = full_name.strip()
    if role is not None and role != user.role.name:
        if user.role.name == RoleName.ADMIN and user.is_active and _active_admin_count(db) <= 1:
            raise BusinessRuleError("cannot change the role of the last active administrator")
        user.role = get_role(db, role)
        revoke_all_sessions(db, user.id, "role_changed")
    db.flush()
    previous, new = audit.changed_fields(before, _snapshot(user))
    if new:
        audit.record(db, actor, "user.updated", "user", user.id, entity_label=user.username,
                     previous=previous, new=new, reason=reason)
    db.commit()
    return user


def set_active(db: Session, actor: Actor, user_id: int, active: bool, reason: str) -> User:
    if not reason.strip():
        raise BusinessRuleError("a reason is required")
    user = get_user(db, user_id)
    if user.is_active == active:
        return user
    if not active:
        if user.id == actor.user_id:
            raise BusinessRuleError("you cannot deactivate your own account")
        if user.role.name == RoleName.ADMIN and _active_admin_count(db) <= 1:
            raise BusinessRuleError("cannot deactivate the last active administrator")
        user.deactivated_at = utcnow()
        revoke_all_sessions(db, user.id, "deactivated")
    else:
        user.deactivated_at = None
        user.failed_login_count = 0
        user.locked_until = None
    user.is_active = active
    audit.record(db, actor, "user.activated" if active else "user.deactivated", "user", user.id,
                 entity_label=user.username, previous={"is_active": not active}, new={"is_active": active},
                 reason=reason)
    db.commit()
    return user


def reset_password(db: Session, actor: Actor, user_id: int, new_password: str, reason: str) -> User:
    user = get_user(db, user_id)
    _check_password(new_password, user.username)
    user.password_hash = hash_secret(new_password)
    user.password_changed_at = utcnow()
    user.must_change_password = True
    user.failed_login_count = 0
    user.locked_until = None
    revoke_all_sessions(db, user.id, "password_reset")
    audit.record(db, actor, "user.password_reset", "user", user.id, entity_label=user.username, reason=reason)
    db.commit()
    return user
