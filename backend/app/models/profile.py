"""Versioned environmental monitoring profiles and their assignment to monitored areas."""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin


class MonitoringProfile(TimestampMixin, Base):
    __tablename__ = "monitoring_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(sa.String(120), unique=True)
    description: Mapped[str | None] = mapped_column(sa.Text)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))

    versions: Mapped[list[MonitoringProfileVersion]] = relationship(
        back_populates="profile", order_by="MonitoringProfileVersion.version"
    )


class MonitoringProfileVersion(Base):
    """Immutable set of limits. A change creates a new version; old versions are preserved."""

    __tablename__ = "monitoring_profile_versions"
    __table_args__ = (
        sa.UniqueConstraint("profile_id", "version"),
        sa.Index("ix_profile_versions_effective", "profile_id", "effective_from"),
        sa.CheckConstraint("temp_min_c < temp_max_c", name="temp_range"),
        sa.CheckConstraint(
            "humidity_min_rh IS NULL OR humidity_max_rh IS NULL OR humidity_min_rh < humidity_max_rh",
            name="humidity_range",
        ),
        sa.CheckConstraint("excursion_delay_seconds >= 0 AND recovery_delay_seconds >= 0", name="delays"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(sa.ForeignKey("monitoring_profiles.id", ondelete="RESTRICT"))
    version: Mapped[int] = mapped_column()
    temp_min_c: Mapped[float] = mapped_column(sa.Float)
    temp_max_c: Mapped[float] = mapped_column(sa.Float)
    humidity_min_rh: Mapped[float | None] = mapped_column(sa.Float)
    humidity_max_rh: Mapped[float | None] = mapped_column(sa.Float)
    excursion_delay_seconds: Mapped[int] = mapped_column()
    recovery_delay_seconds: Mapped[int] = mapped_column()
    temp_hysteresis_c: Mapped[float] = mapped_column(sa.Float, default=0.3)
    humidity_hysteresis_rh: Mapped[float] = mapped_column(sa.Float, default=2.0)
    measurement_interval_seconds: Mapped[int] = mapped_column()
    door_open_alert_seconds: Mapped[int | None] = mapped_column()
    effective_from: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(sa.Text)
    created_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())

    profile: Mapped[MonitoringProfile] = relationship(back_populates="versions")


class ProfileAssignment(Base):
    """Profile applied to a monitored area during [effective_from, effective_to)."""

    __tablename__ = "profile_assignments"
    __table_args__ = (
        sa.Index(
            "uq_profile_assignments_open_area",
            "area_id",
            unique=True,
            postgresql_where=sa.text("effective_to IS NULL"),
        ),
        sa.Index("ix_profile_assignments_area_effective", "area_id", "effective_from"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    area_id: Mapped[int] = mapped_column(sa.ForeignKey("monitored_areas.id", ondelete="RESTRICT"))
    profile_id: Mapped[int] = mapped_column(sa.ForeignKey("monitoring_profiles.id", ondelete="RESTRICT"))
    effective_from: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    effective_to: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(sa.Text)
    assigned_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())

    profile: Mapped[MonitoringProfile] = relationship()
