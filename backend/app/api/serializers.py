"""Conversion of ORM objects / service views into API schemas (no business logic)."""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.alert import Alert
from app.models.excursion import Excursion
from app.models.organization import MonitoredArea
from app.models.profile import MonitoringProfile, ProfileAssignment
from app.models.user import User
from app.rules.engine import UNITS
from app.schemas.alerts import AlertOut, LocationRef
from app.schemas.devices import DeviceOut, DeviceStatusOut, LocationOut
from app.schemas.excursions import ExcursionOut
from app.schemas.profiles import AssignmentOut, ProfileOut, ProfileVersionOut
from app.schemas.sites import AreaOut, ProfileRef
from app.services import excursions as excursion_service
from app.services import profiles as profile_service
from app.services.devices import DeviceView, active_credential


def location_of(area: MonitoredArea | None) -> LocationOut | None:
    if area is None:
        return None
    facility = area.facility
    site = facility.site
    return LocationOut(
        site_id=site.id, site_code=site.code, site_name=site.name,
        facility_id=facility.id, facility_code=facility.code, facility_name=facility.name,
        area_id=area.id, area_code=area.code, area_name=area.name, area_type=area.area_type.value,
    )


def device_out(view: DeviceView, db: Session | None = None) -> DeviceOut:
    d = view.device
    return DeviceOut(
        id=d.id, device_uid=d.device_uid, name=d.name, manufacturer=d.manufacturer, model=d.model,
        serial_number=d.serial_number, device_type=d.device_type, area_id=d.area_id, gateway_id=d.gateway_id,
        gateway_uid=d.gateway.device_uid if d.gateway else None, installation_date=d.installation_date,
        measurement_interval_seconds=d.measurement_interval_seconds,
        heartbeat_timeout_seconds=d.heartbeat_timeout_seconds, communication_protocol=d.communication_protocol,
        admin_state=d.admin_state, admin_state_reason=d.admin_state_reason, is_simulated=d.is_simulated,
        firmware_version=d.firmware_version, notes=d.notes, created_at=d.created_at,
        location=location_of(d.area),
        status=DeviceStatusOut.model_validate(d.status) if d.status else None,
        display_status=view.health.display_status, warnings=view.health.warnings,
        calibration_status=view.health.calibration_status, calibration_due_on=view.health.calibration_due_on,
        has_active_credentials=bool(db and active_credential(db, d.id)),
    )


def area_out(db: Session, area: MonitoredArea) -> AreaOut:
    out = AreaOut.model_validate(area)
    out.site_id = area.facility.site_id
    out.site_code = area.facility.site.code
    out.facility_code = area.facility.code
    assignment = profile_service.current_assignment(db, area.id)
    if assignment:
        out.current_profile = ProfileRef(profile_id=assignment.profile_id, profile_name=assignment.profile.name,
                                         effective_from=assignment.effective_from)
    return out


def assignment_out(a: ProfileAssignment) -> AssignmentOut:
    return AssignmentOut(
        id=a.id, area_id=a.area_id, profile_id=a.profile_id, profile_name=a.profile.name,
        effective_from=a.effective_from, effective_to=a.effective_to, reason=a.reason,
        assigned_by_id=a.assigned_by_id, created_at=a.created_at,
    )


def profile_out(db: Session, profile: MonitoringProfile, assigned_count: int = 0) -> ProfileOut:
    from app.core.timeutil import utcnow

    current = profile_service.version_effective_at(db, profile.id, utcnow())
    latest = profile_service.latest_version(db, profile.id)
    return ProfileOut(
        id=profile.id, name=profile.name, description=profile.description, is_active=profile.is_active,
        created_at=profile.created_at,
        current_version=ProfileVersionOut.model_validate(current) if current else None,
        latest_version=ProfileVersionOut.model_validate(latest) if latest else None,
        assigned_area_count=assigned_count,
    )


# --- alerts / excursions -------------------------------------------------------------------------

def user_names(db: Session, ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = db.execute(select(User.id, User.full_name, User.username).where(User.id.in_(wanted)))
    return {uid: f"{full_name} ({username})" for uid, full_name, username in rows}


def alert_location(alert: Alert | Excursion) -> LocationRef:
    area, site = alert.area, alert.site
    return LocationRef(site_id=site.id if site else None, site_code=site.code if site else None,
                       area_id=area.id if area else None, area_code=area.code if area else None,
                       area_name=area.name if area else None)


def alerts_out(db: Session, alerts: list[Alert]) -> list[AlertOut]:
    names = user_names(db, [i for a in alerts for i in (a.acknowledged_by_id, a.assigned_to_id, a.resolved_by_id)])
    out = []
    for a in alerts:
        item = AlertOut(
            id=a.id, code=a.code, category=a.category, severity=a.severity, status=a.status, is_active=a.is_active,
            is_simulated=a.is_simulated, title=a.title, description=a.description, measured_value=a.measured_value,
            threshold_value=a.threshold_value, unit=a.unit, device_id=a.device_id,
            device_uid=a.device.device_uid if a.device else None, location=alert_location(a),
            excursion_id=a.excursion_id, excursion_code=f"EXC-{a.excursion_id:06d}" if a.excursion_id else None,
            detected_at=a.detected_at, last_occurred_at=a.last_occurred_at, occurrence_count=a.occurrence_count,
            cleared_at=a.cleared_at, acknowledged_at=a.acknowledged_at,
            acknowledged_by=names.get(a.acknowledged_by_id or 0), acknowledgement_note=a.acknowledgement_note,
            assigned_to_id=a.assigned_to_id, assigned_to=names.get(a.assigned_to_id or 0), assigned_at=a.assigned_at,
            resolved_at=a.resolved_at, resolved_by=names.get(a.resolved_by_id or 0),
            resolution_notes=a.resolution_notes, escalation_level=a.escalation_level, escalated_at=a.escalated_at,
        )
        out.append(item)
    return out


def excursion_out(e: Excursion) -> ExcursionOut:
    return ExcursionOut(
        id=e.id, code=e.code, device_id=e.device_id, device_uid=e.device.device_uid, location=alert_location(e),
        metric=e.metric, direction=e.direction, unit=UNITS[e.metric], limit_value=e.limit_value,
        peak_value=e.peak_value, detection_mode=e.detection_mode, is_simulated=e.is_simulated,
        started_at=e.started_at, detected_at=e.detected_at, ended_at=e.ended_at,
        duration_seconds=excursion_service.duration_seconds(e), condition_status=e.condition_status,
        status=e.status, reading_count=e.reading_count, temperature_min_c=e.temperature_min_c,
        temperature_max_c=e.temperature_max_c, humidity_min_rh=e.humidity_min_rh, humidity_max_rh=e.humidity_max_rh,
        profile_version_id=e.profile_version_id, quality_decision=e.quality_decision,
    )
