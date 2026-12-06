"""Import every model so SQLAlchemy metadata (and Alembic) sees all tables."""

from app.models.alert import Alert, Notification
from app.models.audit import AuditEvent
from app.models.calibration import CalibrationRecord
from app.models.device import Device, DeviceCredential, DeviceEvent, DeviceRuleState, DeviceStatus
from app.models.excursion import CorrectiveAction, Excursion
from app.models.organization import Facility, MonitoredArea, Organization, Site
from app.models.profile import MonitoringProfile, MonitoringProfileVersion, ProfileAssignment
from app.models.settings import ServiceHeartbeat, SystemSetting
from app.models.telemetry import SensorReading
from app.models.user import Permission, Role, User, UserSession, role_permissions

__all__ = [
    "Alert",
    "AuditEvent",
    "CalibrationRecord",
    "CorrectiveAction",
    "Device",
    "DeviceCredential",
    "DeviceEvent",
    "DeviceRuleState",
    "DeviceStatus",
    "Excursion",
    "Facility",
    "MonitoredArea",
    "MonitoringProfile",
    "MonitoringProfileVersion",
    "Notification",
    "Organization",
    "Permission",
    "ProfileAssignment",
    "Role",
    "SensorReading",
    "Site",
    "ServiceHeartbeat",
    "SystemSetting",
    "User",
    "UserSession",
    "role_permissions",
]
