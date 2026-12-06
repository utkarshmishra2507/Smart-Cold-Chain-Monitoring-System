"""Devices, their credentials, current status, rule-engine state and communication history."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, enum_type
from app.models.enums import (
    AdminState,
    CommunicationProtocol,
    Connectivity,
    DeviceType,
    Direction,
    Metric,
    RuleStateName,
)

if TYPE_CHECKING:
    from app.models.organization import MonitoredArea


class Device(TimestampMixin, Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    device_uid: Mapped[str] = mapped_column(sa.String(64), unique=True)
    name: Mapped[str] = mapped_column(sa.String(200))
    manufacturer: Mapped[str | None] = mapped_column(sa.String(120))
    model: Mapped[str | None] = mapped_column(sa.String(120))
    serial_number: Mapped[str | None] = mapped_column(sa.String(120))
    device_type: Mapped[DeviceType] = mapped_column(enum_type(DeviceType, "device_type"))
    area_id: Mapped[int | None] = mapped_column(
        sa.ForeignKey("monitored_areas.id", ondelete="RESTRICT"), index=True
    )
    gateway_id: Mapped[int | None] = mapped_column(sa.ForeignKey("devices.id", ondelete="RESTRICT"), index=True)
    installation_date: Mapped[date | None] = mapped_column(sa.Date)
    measurement_interval_seconds: Mapped[int] = mapped_column(default=60)
    heartbeat_timeout_seconds: Mapped[int | None] = mapped_column()
    communication_protocol: Mapped[CommunicationProtocol] = mapped_column(
        enum_type(CommunicationProtocol, "communication_protocol"), default=CommunicationProtocol.MQTT
    )
    admin_state: Mapped[AdminState] = mapped_column(enum_type(AdminState, "admin_state"), default=AdminState.ACTIVE)
    admin_state_reason: Mapped[str | None] = mapped_column(sa.Text)
    is_simulated: Mapped[bool] = mapped_column(default=False)
    firmware_version: Mapped[str | None] = mapped_column(sa.String(60))
    notes: Mapped[str | None] = mapped_column(sa.Text)
    created_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))

    area: Mapped[MonitoredArea | None] = relationship(back_populates="devices", foreign_keys=[area_id])
    gateway: Mapped[Device | None] = relationship(remote_side=[id], foreign_keys=[gateway_id])
    status: Mapped[DeviceStatus] = relationship(
        back_populates="device", uselist=False, lazy="joined", cascade="all, delete-orphan"
    )

    @property
    def measures_humidity(self) -> bool:
        return self.device_type == DeviceType.TEMPERATURE_HUMIDITY_SENSOR


class DeviceCredential(Base):
    """MQTT credential. Only an Argon2 hash of the secret is stored."""

    __tablename__ = "device_credentials"
    __table_args__ = (
        sa.Index(
            "uq_device_credentials_active",
            "device_id",
            unique=True,
            postgresql_where=sa.text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(sa.ForeignKey("devices.id", ondelete="RESTRICT"))
    mqtt_username: Mapped[str] = mapped_column(sa.String(64))
    secret_hash: Mapped[str] = mapped_column(sa.String(255))
    secret_hint: Mapped[str] = mapped_column(sa.String(8))
    broker_provisioned: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    created_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    revoked_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))


class DeviceStatus(Base):
    """Current (latest) state of a device. Historical data lives in readings/events."""

    __tablename__ = "device_status"

    device_id: Mapped[int] = mapped_column(sa.ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    connectivity: Mapped[Connectivity] = mapped_column(
        enum_type(Connectivity, "connectivity"), default=Connectivity.UNKNOWN
    )
    connectivity_changed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    last_reading_recorded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    last_reading_received_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    last_sequence: Mapped[int | None] = mapped_column(sa.BigInteger)
    last_temperature_c: Mapped[float | None] = mapped_column(sa.Float)
    last_humidity_rh: Mapped[float | None] = mapped_column(sa.Float)
    battery_percentage: Mapped[int | None] = mapped_column(sa.SmallInteger)
    signal_strength_dbm: Mapped[int | None] = mapped_column(sa.SmallInteger)
    door_open: Mapped[bool | None] = mapped_column()
    door_open_since: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    firmware_version: Mapped[str | None] = mapped_column(sa.String(60))
    # Retrospective analysis window, set when late/out-of-order readings arrive.
    retro_window_start: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    retro_window_end: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    retro_last_received_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now()
    )

    device: Mapped[Device] = relationship(back_populates="status")


class DeviceRuleState(Base):
    """Persisted state of the excursion state machine for one (device, metric)."""

    __tablename__ = "device_rule_states"

    device_id: Mapped[int] = mapped_column(sa.ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    metric: Mapped[Metric] = mapped_column(enum_type(Metric, "metric"), primary_key=True)
    state: Mapped[RuleStateName] = mapped_column(enum_type(RuleStateName, "rule_state"), default=RuleStateName.NORMAL)
    direction: Mapped[Direction | None] = mapped_column(enum_type(Direction, "direction"))
    violation_started_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    recovery_started_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    excursion_id: Mapped[int | None] = mapped_column(sa.ForeignKey("excursions.id", ondelete="SET NULL"))
    last_value: Mapped[float | None] = mapped_column(sa.Float)
    last_evaluated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class DeviceEvent(Base):
    """Communication history: connectivity changes, LWT, sequence gaps/resets, rejected messages."""

    __tablename__ = "device_events"
    __table_args__ = (sa.Index("ix_device_events_device_time", "device_id", "occurred_at"),)

    id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True)
    device_id: Mapped[int | None] = mapped_column(sa.ForeignKey("devices.id", ondelete="CASCADE"))
    device_uid: Mapped[str | None] = mapped_column(sa.String(64), index=True)
    occurred_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    event_type: Mapped[str] = mapped_column(sa.String(40))
    severity: Mapped[str] = mapped_column(sa.String(16), default="info")
    message: Mapped[str] = mapped_column(sa.Text)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
