"""Idempotent bootstrap: permission catalogue, roles, organisation and initial administrator."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import BusinessRuleError
from app.models.organization import Organization
from app.models.user import Permission, Role, User
from app.security.permissions import PERMISSION_DESCRIPTIONS, ROLE_DEFINITIONS, ROLE_PERMISSIONS
from app.services import audit, users
from app.services.audit import Actor

log = logging.getLogger("app.bootstrap")


def sync_roles_and_permissions(db: Session) -> None:
    perms: dict[str, Permission] = {p.code: p for p in db.execute(select(Permission)).scalars()}
    for code, description in PERMISSION_DESCRIPTIONS.items():
        if code.value not in perms:
            perms[code.value] = Permission(code=code.value, description=description)
            db.add(perms[code.value])
        else:
            perms[code.value].description = description
    db.flush()
    for role_name, (display, description) in ROLE_DEFINITIONS.items():
        role = db.execute(select(Role).where(Role.name == role_name.value)).scalar_one_or_none()
        if role is None:
            role = Role(name=role_name.value, display_name=display, description=description)
            db.add(role)
        role.display_name, role.description = display, description
        role.permissions = [perms[p.value] for p in sorted(ROLE_PERMISSIONS[role_name])]
    db.flush()


def ensure_organization(db: Session, settings: Settings) -> Organization:
    org = db.execute(select(Organization).where(Organization.code == settings.organization_code)).scalar_one_or_none()
    if org is None:
        org = Organization(code=settings.organization_code, name=settings.organization_name,
                           timezone=settings.default_timezone)
        db.add(org)
        db.flush()
        audit.record(db, Actor.system("bootstrap"), "organization.created", "organization", org.id,
                     entity_label=org.name, new={"code": org.code, "name": org.name})
    return org


def ensure_initial_admin(db: Session, settings: Settings) -> User | None:
    existing_admin = db.execute(
        select(User).join(Role).where(Role.name == "admin", User.is_active.is_(True))
    ).first()
    if existing_admin:
        return None
    if not settings.initial_admin_username or not settings.initial_admin_password:
        log.warning("no active administrator exists and INITIAL_ADMIN_USERNAME/PASSWORD are not set")
        return None
    try:
        return users.create_user(
            db,
            Actor.system("bootstrap"),
            username=settings.initial_admin_username,
            full_name="Initial Administrator",
            password=settings.initial_admin_password,
            role="admin",
            email=settings.initial_admin_email,
            # The bootstrap password lives in the deployment's .env: in production it must be replaced
            # at the first sign-in. Development keeps it usable for local work and automated tests.
            must_change_password=settings.environment == "production",
        )
    except BusinessRuleError as exc:
        raise SystemExit(f"Cannot create initial administrator: {exc.message}") from exc


def run(db: Session, settings: Settings) -> None:
    sync_roles_and_permissions(db)
    ensure_organization(db, settings)
    db.commit()
    admin = ensure_initial_admin(db, settings)
    if admin:
        log.info("initial administrator created", extra={"username": admin.username})
    db.commit()
