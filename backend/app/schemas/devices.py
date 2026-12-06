from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import (
    AdminState,
    CalibrationStatus,
    CommunicationProtocol,
    Connectivity,
    DeviceDisplayStatus,
    DeviceType,
)
from app.schemas.common import ORMModel


class DeviceIn(BaseModel):
    device_uid: str = Field(min_length=2, max_length=64, examples=["TEMP-001"])
    name: str = Field(min_length=1, max_length=200)
    manufacturer: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    serial_number: str | None = Field(default=None, max_length=120)
    device_type: DeviceType
    area_id: int | None = None
    gateway_id: int | None = None
    installation_date: date | None = None
    measurement_interval_seconds: int = Field(default=60, ge=5, le=86_400)
    heartbeat_timeout_seconds: int | None = Field(default=None, ge=10, le=7 * 86_400)
    communication_protocol: CommunicationProtocol = CommunicationProtocol.MQTT
    is_simulated: bool = False
    firmware_version: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=4000)


class DeviceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    manufacturer: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    serial_number: str | None = Field(default=None, max_length=120)
    installation_date: date | None = None
    measurement_interval_seconds: int | None = Field(default=None, ge=5, le=86_400)
    heartbeat_timeout_seconds: int | None = Field(default=None, ge=10, le=7 * 86_400)
    communication_protocol: CommunicationProtocol | None = None
    gateway_id: int | None = None
    firmware_version: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=4000)
    reason: str | None = Field(default=None, max_length=2000)


class AssignIn(BaseModel):
    area_id: int
    reason: str = Field(min_length=3, max_length=2000)


class AdminStateIn(BaseModel):
    state: AdminState
    reason: str = Field(min_length=3, max_length=2000)


class DeviceStatusOut(ORMModel):
    connectivity: Connectivity
    connectivity_changed_at: datetime | None
    last_seen_at: datetime | None
    last_reading_recorded_at: datetime | None
    last_reading_received_at: datetime | None
    last_sequence: int | None
    last_temperature_c: float | None
    last_humidity_rh: float | None
    battery_percentage: int | None
    signal_strength_dbm: int | None
    door_open: bool | None
    door_open_since: datetime | None


class LocationOut(BaseModel):
    site_id: int
    site_code: str
    site_name: str
    facility_id: int
    facility_code: str
    facility_name: str
    area_id: int
    area_code: str
    area_name: str
    area_type: str


class DeviceOut(BaseModel):
    id: int
    device_uid: str
    name: str
    manufacturer: str | None
    model: str | None
    serial_number: str | None
    device_type: DeviceType
    area_id: int | None
    gateway_id: int | None
    gateway_uid: str | None
    installation_date: date | None
    measurement_interval_seconds: int
    heartbeat_timeout_seconds: int | None
    communication_protocol: CommunicationProtocol
    admin_state: AdminState
    admin_state_reason: str | None
    is_simulated: bool
    firmware_version: str | None
    notes: str | None
    created_at: datetime
    location: LocationOut | None
    status: DeviceStatusOut | None
    display_status: DeviceDisplayStatus
    warnings: list[str]
    calibration_status: CalibrationStatus
    calibration_due_on: date | None
    has_active_credentials: bool = False


class CredentialOut(BaseModel):
    device_uid: str
    mqtt_username: str
    mqtt_password: str = Field(description="Shown once. Store it securely in the device configuration.")
    mqtt_host_hint: str
    telemetry_topic: str
    status_topic: str
    broker_provisioned: bool
    issued_at: datetime


class CredentialIssueIn(BaseModel):
    reason: str = Field(default="initial provisioning", min_length=3, max_length=2000)


class DeviceEventOut(ORMModel):
    id: int
    occurred_at: datetime
    event_type: str
    severity: str
    message: str
    details: dict[str, Any] | None


class DeleteIn(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)
