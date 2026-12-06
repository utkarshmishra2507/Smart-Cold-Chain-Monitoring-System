"""Permission catalogue and default role → permission mapping.

The catalogue is synchronised into the ``permissions``/``role_permissions`` tables by the
bootstrap command. Authorisation checks at runtime read the user's role permissions from the
database, so the mapping is data, while this module is the reviewed source of truth.
"""

from __future__ import annotations

from enum import StrEnum

from app.models.enums import RoleName


class P(StrEnum):
    USER_MANAGE = "user.manage"
    SITE_MANAGE = "site.manage"
    DEVICE_MANAGE = "device.manage"
    DEVICE_CREDENTIALS = "device.credentials"
    PROFILE_MANAGE = "profile.manage"
    SETTINGS_MANAGE = "settings.manage"
    MONITORING_VIEW = "monitoring.view"
    ALERT_VIEW = "alert.view"
    ALERT_ACKNOWLEDGE = "alert.acknowledge"
    ALERT_RESOLVE = "alert.resolve"
    EXCURSION_VIEW = "excursion.view"
    EXCURSION_ACKNOWLEDGE = "excursion.acknowledge"
    EXCURSION_INVESTIGATE = "excursion.investigate"
    EXCURSION_RESOLVE = "excursion.resolve"
    EXCURSION_QUALITY_DECISION = "excursion.quality_decision"
    EXCURSION_CLOSE = "excursion.close"
    CALIBRATION_VIEW = "calibration.view"
    CALIBRATION_MANAGE = "calibration.manage"
    REPORT_VIEW = "report.view"
    AUDIT_VIEW = "audit.view"
    SIMULATOR_CONTROL = "simulator.control"


PERMISSION_DESCRIPTIONS: dict[P, str] = {
    P.USER_MANAGE: "Create, edit and deactivate users",
    P.SITE_MANAGE: "Manage sites, facilities and monitored areas",
    P.DEVICE_MANAGE: "Register, edit, assign and disable devices",
    P.DEVICE_CREDENTIALS: "Issue or rotate device MQTT credentials",
    P.PROFILE_MANAGE: "Configure monitoring profiles and assignments",
    P.SETTINGS_MANAGE: "Change system settings",
    P.MONITORING_VIEW: "View dashboards, live monitoring and readings",
    P.ALERT_VIEW: "View alerts",
    P.ALERT_ACKNOWLEDGE: "Acknowledge and assign alerts",
    P.ALERT_RESOLVE: "Resolve alerts",
    P.EXCURSION_VIEW: "View excursions",
    P.EXCURSION_ACKNOWLEDGE: "Acknowledge excursions",
    P.EXCURSION_INVESTIGATE: "Record investigation details and corrective actions",
    P.EXCURSION_RESOLVE: "Mark an investigation complete and submit for quality review",
    P.EXCURSION_QUALITY_DECISION: "Record the quality decision for an excursion",
    P.EXCURSION_CLOSE: "Close an excursion investigation",
    P.CALIBRATION_VIEW: "View calibration records",
    P.CALIBRATION_MANAGE: "Create and update calibration records",
    P.REPORT_VIEW: "Generate and download reports",
    P.AUDIT_VIEW: "View the audit trail",
    P.SIMULATOR_CONTROL: "Start/stop simulated devices (development/validation only)",
}

ROLE_DEFINITIONS: dict[RoleName, tuple[str, str]] = {
    RoleName.ADMIN: ("Administrator", "Manages users, infrastructure, devices, profiles and settings"),
    RoleName.OPERATOR: ("Operator", "Monitors devices, acknowledges alerts and investigates excursions"),
    RoleName.QUALITY_MANAGER: ("Quality Manager", "Reviews excursions and records quality decisions"),
    RoleName.VIEWER: ("Viewer", "Read-only access to dashboards and reports"),
}

_VIEW = {P.MONITORING_VIEW, P.ALERT_VIEW, P.EXCURSION_VIEW, P.CALIBRATION_VIEW, P.REPORT_VIEW}

ROLE_PERMISSIONS: dict[RoleName, set[P]] = {
    RoleName.ADMIN: _VIEW
    | {
        P.USER_MANAGE,
        P.SITE_MANAGE,
        P.DEVICE_MANAGE,
        P.DEVICE_CREDENTIALS,
        P.PROFILE_MANAGE,
        P.SETTINGS_MANAGE,
        P.ALERT_ACKNOWLEDGE,
        P.ALERT_RESOLVE,
        P.EXCURSION_ACKNOWLEDGE,
        P.EXCURSION_INVESTIGATE,
        P.EXCURSION_RESOLVE,
        P.CALIBRATION_MANAGE,
        P.AUDIT_VIEW,
        P.SIMULATOR_CONTROL,
    },
    RoleName.OPERATOR: _VIEW
    | {
        P.ALERT_ACKNOWLEDGE,
        P.ALERT_RESOLVE,
        P.EXCURSION_ACKNOWLEDGE,
        P.EXCURSION_INVESTIGATE,
        P.EXCURSION_RESOLVE,
    },
    # Segregation of duties: only quality managers can record quality decisions and close.
    RoleName.QUALITY_MANAGER: _VIEW
    | {
        P.ALERT_ACKNOWLEDGE,
        P.ALERT_RESOLVE,
        P.EXCURSION_ACKNOWLEDGE,
        P.EXCURSION_INVESTIGATE,
        P.EXCURSION_QUALITY_DECISION,
        P.EXCURSION_CLOSE,
        P.CALIBRATION_MANAGE,
        P.AUDIT_VIEW,
    },
    RoleName.VIEWER: set(_VIEW),
}
