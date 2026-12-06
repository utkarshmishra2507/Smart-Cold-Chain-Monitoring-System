"""Authentication endpoints."""

from __future__ import annotations

from collections.abc import Iterable

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AuthenticationError, RateLimitedError
from app.database.session import get_db
from app.models.user import User
from app.schemas.users import ChangePasswordIn, LoginIn, LoginOut, MeOut, UserOut
from app.security.dependencies import Principal, client_ip, get_principal, request_id
from app.security.rate_limit import SlidingWindowRateLimiter
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

_settings = get_settings()
# Failed-login limiters (per username and per client IP). Successful logins are not counted.
login_limiter = SlidingWindowRateLimiter(_settings.login_rate_limit_attempts, _settings.login_rate_limit_window_seconds)
ip_login_limiter = SlidingWindowRateLimiter(
    _settings.login_rate_limit_attempts * 3, _settings.login_rate_limit_window_seconds
)


def me_out(user: User, permissions: Iterable[str]) -> MeOut:
    return MeOut(**UserOut.model_validate(user).model_dump(), permissions=sorted(permissions))


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)) -> LoginOut:
    ip = client_ip(request) or "unknown"
    user_key = body.username.strip().lower()
    if not ip_login_limiter.allowed(ip) or not login_limiter.allowed(user_key):
        raise RateLimitedError("Too many failed login attempts. Please wait and try again.")
    try:
        result = auth_service.login(
            db,
            body.username,
            body.password,
            ip_address=ip,
            user_agent=request.headers.get("user-agent"),
            request_id=request_id(request),
        )
    except AuthenticationError:
        ip_login_limiter.record(ip)
        login_limiter.record(user_key)
        raise
    return LoginOut(
        access_token=result.token,
        expires_at=result.expires_at,
        user=me_out(result.user, result.user.permission_codes),
    )


@router.post("/logout", status_code=204)
def logout(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> None:
    auth_service.logout(db, principal.user, principal.session, principal.actor)


@router.get("/me", response_model=MeOut)
def me(principal: Principal = Depends(get_principal)) -> MeOut:
    return me_out(principal.user, principal.permissions)


@router.post("/change-password", status_code=204)
def change_password(
    body: ChangePasswordIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)
) -> None:
    auth_service.change_password(
        db, principal.user, principal.session, principal.actor, body.current_password, body.new_password
    )
