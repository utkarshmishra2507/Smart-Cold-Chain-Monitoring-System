"""JWT access tokens bound to server-side sessions (so logout/deactivation revoke immediately)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import jwt

from app.core.config import get_settings
from app.core.errors import AuthenticationError


@dataclass(frozen=True)
class TokenClaims:
    user_id: int
    session_id: uuid.UUID
    expires_at: datetime


def create_access_token(user_id: int, session_id: uuid.UUID, issued_at: datetime, ttl: timedelta) -> str:
    settings = get_settings()
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "iat": int(issued_at.timestamp()),
        "exp": int((issued_at + ttl).timestamp()),
        "typ": "access",
        "iss": "coldchain-guardian",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> TokenClaims:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer="coldchain-guardian",
            options={"require": ["exp", "sub", "sid", "iat"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("invalid or expired token") from exc
    if payload.get("typ") != "access":
        raise AuthenticationError("invalid token type")
    try:
        return TokenClaims(
            user_id=int(payload["sub"]),
            session_id=uuid.UUID(payload["sid"]),
            expires_at=datetime.fromtimestamp(payload["exp"]).astimezone(),
        )
    except (ValueError, KeyError) as exc:
        raise AuthenticationError("malformed token") from exc
