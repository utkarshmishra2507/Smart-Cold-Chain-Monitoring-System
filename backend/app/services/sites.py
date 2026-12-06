"""Sites, facilities and monitored areas."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.timeutil import is_valid_timezone
from app.models.device import Device
from app.models.enums import AdminState
from app.models.organization import Facility, MonitoredArea, Organization, Site
from app.services import audit
from app.services.audit import Actor

CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,39}$")

SITE_FIELDS = ("code", "name", "address", "city", "country", "timezone", "contact_name", "contact_phone",
               "contact_email", "is_active")
FACILITY_FIELDS = ("code", "name", "site_id", "facility_type", "description", "is_active")
AREA_FIELDS = ("code", "name", "facility_id", "area_type", "description", "is_active")


def _validate_code(code: str) -> str:
    code = code.strip().upper()
    if not CODE_RE.match(code):
        raise BusinessRuleError("code must be 3-40 characters of A-Z, 0-9 and '-' (e.g. SITE-DEL-001)")
    return code


def _ensure_code_free(db: Session, model: type, code: str, exclude_id: int | None = None) -> None:
    stmt = select(model.id).where(model.code == code)  # type: ignore[attr-defined]
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)  # type: ignore[attr-defined]
    if db.execute(stmt).first():
        raise ConflictError(f"code '{code}' is already in use")


def _apply(obj: Any, data: dict[str, Any]) -> None:
    for key, value in data.items():
        setattr(obj, key, value.strip() if isinstance(value, str) else value)


# --- sites ---------------------------------------------------------------------------------

def default_organization(db: Session) -> Organization:
    org = db.execute(select(Organization).order_by(Organization.id)).scalars().first()
    if org is None:
        raise BusinessRuleError("organisation not initialised; run the bootstrap command")
    return org


def list_sites(db: Session, include_inactive: bool = True) -> list[Site]:
    stmt = select(Site).order_by(Site.code)
    if not include_inactive:
        stmt = stmt.where(Site.is_active.is_(True))
    return list(db.execute(stmt).scalars())


def get_site(db: Session, site_id: int) -> Site:
    site = db.get(Site, site_id)
    if site is None:
        raise NotFoundError("site not found")
    return site


def create_site(db: Session, actor: Actor, data: dict[str, Any]) -> Site:
    data["code"] = _validate_code(data["code"])
    _ensure_code_free(db, Site, data["code"])
    if not is_valid_timezone(data.get("timezone") or "UTC"):
        raise BusinessRuleError(f"unknown timezone '{data.get('timezone')}'")
    site = Site(organization_id=default_organization(db).id)
    _apply(site, data)
    db.add(site)
    db.flush()
    audit.record(db, actor, "site.created", "site", site.id, entity_label=site.code,
                 new=audit.snapshot(site, SITE_FIELDS))
    db.commit()
    return site


def update_site(db: Session, actor: Actor, site_id: int, data: dict[str, Any], reason: str | None = None) -> Site:
    site = get_site(db, site_id)
    before = audit.snapshot(site, SITE_FIELDS)
    if "code" in data:
        data["code"] = _validate_code(data["code"])
        _ensure_code_free(db, Site, data["code"], exclude_id=site.id)
    if "timezone" in data and not is_valid_timezone(data["timezone"]):
        raise BusinessRuleError(f"unknown timezone '{data['timezone']}'")
    if data.get("is_active") is False:
        active = db.execute(
            select(func.count()).select_from(Facility).where(Facility.site_id == site.id, Facility.is_active)
        ).scalar_one()
        if active:
            raise BusinessRuleError("deactivate the site's facilities first")
    _apply(site, data)
    db.flush()
    previous, new = audit.changed_fields(before, audit.snapshot(site, SITE_FIELDS))
    if new:
        audit.record(db, actor, "site.updated", "site", site.id, entity_label=site.code, previous=previous, new=new,
                     reason=reason)
    db.commit()
    return site


# --- facilities ----------------------------------------------------------------------------

def list_facilities(db: Session, site_id: int | None = None) -> list[Facility]:
    stmt = select(Facility).order_by(Facility.code)
    if site_id is not None:
        stmt = stmt.where(Facility.site_id == site_id)
    return list(db.execute(stmt).scalars())


def get_facility(db: Session, facility_id: int) -> Facility:
    facility = db.get(Facility, facility_id)
    if facility is None:
        raise NotFoundError("facility not found")
    return facility


def create_facility(db: Session, actor: Actor, data: dict[str, Any]) -> Facility:
    data["code"] = _validate_code(data["code"])
    _ensure_code_free(db, Facility, data["code"])
    site = get_site(db, data["site_id"])
    if not site.is_active:
        raise BusinessRuleError("cannot add a facility to an inactive site")
    facility = Facility()
    _apply(facility, data)
    db.add(facility)
    db.flush()
    audit.record(db, actor, "facility.created", "facility", facility.id, entity_label=facility.code,
                 new=audit.snapshot(facility, FACILITY_FIELDS))
    db.commit()
    return facility


def update_facility(
    db: Session, actor: Actor, facility_id: int, data: dict[str, Any], reason: str | None = None
) -> Facility:
    facility = get_facility(db, facility_id)
    before = audit.snapshot(facility, FACILITY_FIELDS)
    if "code" in data:
        data["code"] = _validate_code(data["code"])
        _ensure_code_free(db, Facility, data["code"], exclude_id=facility.id)
    if "site_id" in data:
        get_site(db, data["site_id"])
    if data.get("is_active") is False:
        active = db.execute(
            select(func.count()).select_from(MonitoredArea).where(
                MonitoredArea.facility_id == facility.id, MonitoredArea.is_active
            )
        ).scalar_one()
        if active:
            raise BusinessRuleError("deactivate the facility's monitored areas first")
    _apply(facility, data)
    db.flush()
    previous, new = audit.changed_fields(before, audit.snapshot(facility, FACILITY_FIELDS))
    if new:
        audit.record(db, actor, "facility.updated", "facility", facility.id, entity_label=facility.code,
                     previous=previous, new=new, reason=reason)
    db.commit()
    return facility


# --- monitored areas -------------------------------------------------------------------------

def list_areas(db: Session, facility_id: int | None = None, site_id: int | None = None) -> list[MonitoredArea]:
    stmt = select(MonitoredArea).join(Facility).order_by(MonitoredArea.code)
    if facility_id is not None:
        stmt = stmt.where(MonitoredArea.facility_id == facility_id)
    if site_id is not None:
        stmt = stmt.where(Facility.site_id == site_id)
    return list(db.execute(stmt).scalars())


def get_area(db: Session, area_id: int) -> MonitoredArea:
    area = db.get(MonitoredArea, area_id)
    if area is None:
        raise NotFoundError("monitored area not found")
    return area


def create_area(db: Session, actor: Actor, data: dict[str, Any]) -> MonitoredArea:
    data["code"] = _validate_code(data["code"])
    _ensure_code_free(db, MonitoredArea, data["code"])
    facility = get_facility(db, data["facility_id"])
    if not facility.is_active:
        raise BusinessRuleError("cannot add an area to an inactive facility")
    area = MonitoredArea()
    _apply(area, data)
    db.add(area)
    db.flush()
    audit.record(db, actor, "area.created", "monitored_area", area.id, entity_label=area.code,
                 new=audit.snapshot(area, AREA_FIELDS))
    db.commit()
    return area


def update_area(
    db: Session, actor: Actor, area_id: int, data: dict[str, Any], reason: str | None = None
) -> MonitoredArea:
    area = get_area(db, area_id)
    before = audit.snapshot(area, AREA_FIELDS)
    if "code" in data:
        data["code"] = _validate_code(data["code"])
        _ensure_code_free(db, MonitoredArea, data["code"], exclude_id=area.id)
    if "facility_id" in data:
        get_facility(db, data["facility_id"])
    if data.get("is_active") is False:
        active_devices = db.execute(
            select(func.count()).select_from(Device).where(
                Device.area_id == area.id, Device.admin_state != AdminState.DISABLED
            )
        ).scalar_one()
        if active_devices:
            raise BusinessRuleError("reassign or disable the area's devices first")
    _apply(area, data)
    db.flush()
    previous, new = audit.changed_fields(before, audit.snapshot(area, AREA_FIELDS))
    if new:
        audit.record(db, actor, "area.updated", "monitored_area", area.id, entity_label=area.code,
                     previous=previous, new=new, reason=reason)
    db.commit()
    return area


def hierarchy(db: Session) -> list[dict[str, Any]]:
    """Site → facility → area tree with device counts (single round of queries)."""
    device_counts = dict(
        db.execute(
            select(Device.area_id, func.count())
            .where(Device.area_id.is_not(None), Device.admin_state != AdminState.DISABLED)
            .group_by(Device.area_id)
        ).all()
    )
    sites = list_sites(db)
    facilities = list_facilities(db)
    areas = list_areas(db)
    tree: list[dict[str, Any]] = []
    for site in sites:
        site_node = {"site": site, "facilities": []}
        for facility in (f for f in facilities if f.site_id == site.id):
            site_node["facilities"].append({
                "facility": facility,
                "areas": [
                    {"area": a, "device_count": device_counts.get(a.id, 0)}
                    for a in areas if a.facility_id == facility.id
                ],
            })
        tree.append(site_node)
    return tree
