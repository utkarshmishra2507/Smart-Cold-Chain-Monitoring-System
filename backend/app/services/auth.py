"""Authentication: login with lockout, server-side sessions, logout, password change."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AuthenticationError, BusinessRuleError
from app.core.timeutil import utcnow
from app.models.enums import ActorType
from app.models.user import User, UserSession
from app.security.passwords import (
    burn_verification_time,
    hash_secret,
    needs_rehash,
    validate_password_policy,
    verify_secret,
)
from app.security.tokens import create_access_token
from app.services import audit
from app.services.audit import Actor

GENERIC_LOGIN_ERROR = "Invalid username or password"


@dataclass
class LoginResult:
    token: str
    expires_at: datetime
    user: User
    session: UserSession


def actor_for(user: User, ip: str | None = None, request_id: str | None = None) -> Actor:
    return Actor(type=ActorType.USER, user_id=user.id, name=user.username, ip_address=ip, request_id=request_id)


def login(
    db: Session,
    username: str,
    password: str,
    *,
    ip_address: str | None,
    user_agent: str | None,
    request_id: str | None = None,
) -> LoginResult:
    settings = get_settings()
    now = utcnow()
    user = db.execute(select(User).where(func.lower(User.username) == username.strip().lower())).scalar_one_or_none()
    anonymous = Actor(type=ActorType.USER, user_id=None, name=username[:60] or "anonymous", ip_address=ip_address,
                      request_id=request_id)

    if user is None:
        burn_verification_time(password)
        audit.record(db, anonymous, "auth.login_failed", "user", None, new={"reason": "unknown_user"})
        db.commit()
        raise AuthenticationError(GENERIC_LOGIN_ERROR)

    actor = actor_for(user, ip_address, request_id)
    if user.locked_until and user.locked_until > now:
        burn_verification_time(password)
        audit.record(db, actor, "auth.login_failed", "user", user.id, entity_label=user.username,
                     new={"reason": "account_locked"})
        db.commit()
        raise AuthenticationError("Account temporarily locked after repeated failed logins. Try again later.",
                                  code="account_locked")

    password_ok = verify_secret(password, user.password_hash)
    if not password_ok or not user.is_active:
        reason = "bad_password" if not password_ok else "inactive_user"
        if reason == "bad_password":
            user.failed_login_count += 1
            if user.failed_login_count >= settings.account_lockout_threshold:
                user.locked_until = now + timedelta(minutes=settings.account_lockout_minutes)
                user.failed_login_count = 0
                audit.record(db, Actor.system(), "user.locked", "user", user.id, entity_label=user.username,
                             new={"locked_until": user.locked_until})
        audit.record(db, actor, "auth.login_failed", "user", user.id, entity_label=user.username,
                     new={"reason": reason})
        db.commit()
        raise AuthenticationError(GENERIC_LOGIN_ERROR)

    if needs_rehash(user.password_hash):
        user.password_hash = hash_secret(password)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    ttl = timedelta(minutes=settings.access_token_ttl_minutes)
    session = UserSession(
        user_id=user.id,
        expires_at=now + ttl,
        ip_address=ip_address,
        user_agent=(user_agent or "")[:300] or None,
    )
    db.add(session)
    db.flush()
    token = create_access_token(user.id, session.id, now, ttl)
    audit.record(db, actor, "auth.login", "user", user.id, entity_label=user.username,
                 new={"session_id": str(session.id)})
    db.commit()
    return LoginResult(token=token, expires_at=session.expires_at, user=user, session=session)


def logout(db: Session, user: User, session: UserSession, actor: Actor) -> None:
    session.revoked_at = utcnow()
    session.revoked_reason = "logout"
    audit.record(db, actor, "auth.logout", "user", user.id, entity_label=user.username,
                 new={"session_id": str(session.id)})
    db.commit()


def revoke_all_sessions(db: Session, user_id: int, reason: str, except_session_id: object | None = None) -> None:
    stmt = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow(), revoked_reason=reason)
    )
    if except_session_id is not None:
        stmt = stmt.where(UserSession.id != except_session_id)
    db.execute(stmt)


def change_password(
    db: Session, user: User, session: UserSession, actor: Actor, current_password: str, new_password: str
) -> None:
    if not verify_secret(current_password, user.password_hash):
        raise BusinessRuleError("current password is incorrect", code="invalid_current_password")
    if verify_secret(new_password, user.password_hash):
        raise BusinessRuleError("new password must differ from the current password")
    problems = validate_password_policy(new_password, username=user.username,
                                        min_length=get_settings().password_min_length)
    if problems:
        raise BusinessRuleError("Password " + "; ".join(problems), code="password_policy")
    user.password_hash = hash_secret(new_password)
    user.password_changed_at = utcnow()
    user.must_change_password = False
    revoke_all_sessions(db, user.id, "password_changed", except_session_id=session.id)
    audit.record(db, actor, "user.password_changed", "user", user.id, entity_label=user.username)
    db.commit()
