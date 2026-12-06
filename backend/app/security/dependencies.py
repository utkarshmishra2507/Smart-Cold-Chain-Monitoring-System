"""FastAPI dependencies for authentication and permission checks.

Every protected route declares ``Depends(require(P.SOMETHING))``. Hiding UI elements in the
frontend is a convenience only; these checks are the security boundary.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import AuthenticationError, PermissionDeniedError
from app.core.timeutil import utcnow
from app.database.session import get_db
from app.models.user import User, UserSession
from app.security.permissions import P
from app.security.tokens import decode_access_token
from app.services.audit import Actor
from app.services.auth import actor_for

_bearer = HTTPBearer(auto_error=False)


@dataclass
class Principal:
    user: User
    session: UserSession
    permissions: frozenset[str]
    actor: Actor

    def has(self, permission: str) -> bool:
        return permission in self.permissions


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def get_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("authentication required")
    claims = decode_access_token(credentials.credentials)
    session = db.get(UserSession, claims.session_id)
    now = utcnow()
    if (
        session is None
        or session.user_id != claims.user_id
        or session.revoked_at is not None
        or session.expires_at <= now
    ):
        raise AuthenticationError("session expired or revoked")
    user = db.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("account is not active")
    return Principal(
        user=user,
        session=session,
        permissions=frozenset(user.permission_codes),
        actor=actor_for(user, client_ip(request), request_id(request)),
    )


def require(*permissions: P) -> Callable[..., Principal]:
    def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        missing = [p for p in permissions if p not in principal.permissions]
        if missing:
            raise PermissionDeniedError(f"missing permission: {', '.join(missing)}")
        return principal

    return dependency
