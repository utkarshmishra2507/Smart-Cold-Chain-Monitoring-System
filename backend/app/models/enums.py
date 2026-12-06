"""Enumerations shared by models, schemas and services."""

from __future__ import annotations

from enum import StrEnum


class RoleName(StrEnum):
    ADMIN = "admin"
    OPERATOR = "operator"
    QUALITY_MANAGER = "quality_manager"
    VIEWER = "viewer"


class FacilityType(StrEnum):
    WAREHOUSE = "warehouse"
    DISTRIBUTION_CENTER = "distribution_center"
    PHARMACY = "pharmacy"
    HOSPITAL = "hospital"
    CLINIC = "clinic"
    LABORATORY = "laboratory"
    OTHER = "other"


class AreaType(StrEnum):
    REFRIGERATOR = "refrigerator"
    VACCINE_REFRIGERATOR = "vaccine_refrigerator"
    FREEZER = "freezer"
    ULTRA_LOW_FREEZER = "ultra_low_freezer"
    COLD_ROOM = "cold_room"
    WAREHOUSE_ZONE = "warehouse_zone"
    LABORATORY = "laboratory"
    OTHER = "other"


class DeviceType(StrEnum):
    TEMPERATURE_SENSOR = "temperature_sensor"
    TEMPERATURE_HUMIDITY_SENSOR = "temperature_humidity_sensor"
    GATEWAY = "gateway"


class CommunicationProtocol(StrEnum):
    MQTT = "mqtt"
    MQTT_VIA_GATEWAY = "mqtt_via_gateway"


class AdminState(StrEnum):
    ACTIVE = "active"
    MAINTENANCE = "maintenance"
    DISABLED = "disabled"


class Connectivity(StrEnum):
    UNKNOWN = "unknown"  # registered but never communicated
    ONLINE = "online"
    OFFLINE = "offline"


class DeviceDisplayStatus(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"
    WARNING = "warning"
    MAINTENANCE = "maintenance"
    DISABLED = "disabled"


class Metric(StrEnum):
    TEMPERATURE = "temperature"
    HUMIDITY = "humidity"


class Direction(StrEnum):
    HIGH = "high"
    LOW = "low"


class RuleStateName(StrEnum):
    NORMAL = "normal"
    PENDING = "pending"
    EXCURSION = "excursion"
    RECOVERING = "recovering"


class ReadingStatus(StrEnum):
    NORMAL = "normal"
    HIGH = "high"
    LOW = "low"
    NOT_EVALUATED = "not_evaluated"


class AlertCategory(StrEnum):
    TEMPERATURE_HIGH = "temperature_high"
    TEMPERATURE_LOW = "temperature_low"
    HUMIDITY_HIGH = "humidity_high"
    HUMIDITY_LOW = "humidity_low"
    SENSOR_OFFLINE = "sensor_offline"
    GATEWAY_OFFLINE = "gateway_offline"
    LOW_BATTERY = "low_battery"
    DOOR_OPEN = "door_open"
    CALIBRATION_OVERDUE = "calibration_overdue"
    CALIBRATION_DUE = "calibration_due"
    MISSING_READINGS = "missing_readings"


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class AlertStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class ExcursionStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    UNDER_INVESTIGATION = "under_investigation"
    RESOLVED = "resolved"
    CLOSED = "closed"


class ConditionStatus(StrEnum):
    ACTIVE = "active"
    RECOVERED = "recovered"


class DetectionMode(StrEnum):
    REAL_TIME = "real_time"
    RETROSPECTIVE = "retrospective"


class QualityDecision(StrEnum):
    RELEASE_NO_IMPACT = "release_no_impact"
    RELEASE_WITH_JUSTIFICATION = "release_with_justification"
    QUARANTINE_PENDING_ASSESSMENT = "quarantine_pending_assessment"
    REJECT_AND_DESTROY = "reject_and_destroy"
    NO_PRODUCT_AFFECTED = "no_product_affected"
    OTHER = "other"


class CorrectiveActionType(StrEnum):
    IMMEDIATE = "immediate"
    CORRECTIVE = "corrective"
    PREVENTIVE = "preventive"


class CorrectiveActionStatus(StrEnum):
    OPEN = "open"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class CalibrationResult(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    ADJUSTED = "adjusted"


class CalibrationStatus(StrEnum):
    VALID = "valid"
    DUE_SOON = "due_soon"
    OVERDUE = "overdue"
    NOT_CALIBRATED = "not_calibrated"


class NotificationChannel(StrEnum):
    IN_APP = "in_app"
    EMAIL = "email"


class DeliveryStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"


class ActorType(StrEnum):
    USER = "user"
    SYSTEM = "system"
    DEVICE = "device"
