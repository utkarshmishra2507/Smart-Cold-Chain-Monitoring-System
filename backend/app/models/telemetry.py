"""Immutable sensor measurements."""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, enum_type
from app.models.enums import ReadingStatus


class SensorReading(Base):
    """One measurement. Rows are never updated or deleted (enforced by a DB trigger).

    The primary key includes ``recorded_at`` so the table can be converted into a
    TimescaleDB hypertable without schema changes.
    """

    __tablename__ = "sensor_readings"
    __table_args__ = (
        sa.UniqueConstraint("device_id", "sequence", "recorded_at", name="uq_sensor_readings_identity"),
        sa.Index("ix_sensor_readings_device_time", "device_id", "recorded_at"),
        sa.Index("ix_sensor_readings_area_time", "area_id", "recorded_at"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), primary_key=True)
    received_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    device_id: Mapped[int] = mapped_column(sa.ForeignKey("devices.id", ondelete="RESTRICT"))
    area_id: Mapped[int | None] = mapped_column(sa.ForeignKey("monitored_areas.id", ondelete="RESTRICT"))
    via_gateway_id: Mapped[int | None] = mapped_column(sa.ForeignKey("devices.id", ondelete="RESTRICT"))
    sequence: Mapped[int] = mapped_column(sa.BigInteger)
    temperature_c: Mapped[float | None] = mapped_column(sa.Float)
    humidity_rh: Mapped[float | None] = mapped_column(sa.Float)
    battery_percentage: Mapped[int | None] = mapped_column(sa.SmallInteger)
    signal_strength_dbm: Mapped[int | None] = mapped_column(sa.SmallInteger)
    door_open: Mapped[bool | None] = mapped_column()
    is_simulated: Mapped[bool] = mapped_column(default=False)
    is_late: Mapped[bool] = mapped_column(default=False)
    is_out_of_order: Mapped[bool] = mapped_column(default=False)
    temperature_status: Mapped[ReadingStatus] = mapped_column(
        enum_type(ReadingStatus, "temperature_status"), default=ReadingStatus.NOT_EVALUATED
    )
    humidity_status: Mapped[ReadingStatus] = mapped_column(
        enum_type(ReadingStatus, "humidity_status"), default=ReadingStatus.NOT_EVALUATED
    )
    profile_version_id: Mapped[int | None] = mapped_column(
        sa.ForeignKey("monitoring_profile_versions.id", ondelete="RESTRICT")
    )
