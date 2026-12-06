"""Alerts and user notifications."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, enum_type
from app.models.enums import AlertCategory, AlertSeverity, AlertStatus, DeliveryStatus, NotificationChannel

if TYPE_CHECKING:
    from app.models.device import Device
    from app.models.organization import MonitoredArea, Site


class Alert(TimestampMixin, Base):
    __tablename__ = "alerts"
    __table_args__ = (
        # At most one unresolved alert per condition: prevents notification flooding.
        sa.Index(
            "uq_alerts_open_dedup_key",
            "dedup_key",
            unique=True,
            postgresql_where=sa.text("status <> 'resolved'"),
        ),
        sa.Index("ix_alerts_status_severity", "status", "severity"),
        sa.Index("ix_alerts_device_detected", "device_id", "detected_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int | None] = mapped_column(sa.ForeignKey("devices.id", ondelete="RESTRICT"))
    area_id: Mapped[int | None] = mapped_column(sa.ForeignKey("monitored_areas.id", ondelete="RESTRICT"))
    site_id: Mapped[int | None] = mapped_column(sa.ForeignKey("sites.id", ondelete="RESTRICT"))
    excursion_id: Mapped[int | None] = mapped_column(sa.ForeignKey("excursions.id", ondelete="RESTRICT"), index=True)
    category: Mapped[AlertCategory] = mapped_column(enum_type(AlertCategory, "alert_category"))
    severity: Mapped[AlertSeverity] = mapped_column(enum_type(AlertSeverity, "alert_severity"))
    status: Mapped[AlertStatus] = mapped_column(enum_type(AlertStatus, "alert_status"), default=AlertStatus.OPEN)
    is_active: Mapped[bool] = mapped_column(default=True)
    is_simulated: Mapped[bool] = mapped_column(default=False)
    title: Mapped[str] = mapped_column(sa.String(300))
    description: Mapped[str] = mapped_column(sa.Text)
    measured_value: Mapped[float | None] = mapped_column(sa.Float)
    threshold_value: Mapped[float | None] = mapped_column(sa.Float)
    unit: Mapped[str | None] = mapped_column(sa.String(16))
    dedup_key: Mapped[str] = mapped_column(sa.String(160))
    detected_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    last_occurred_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    occurrence_count: Mapped[int] = mapped_column(default=1)
    cleared_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    acknowledged_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="RESTRICT"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    acknowledgement_note: Mapped[str | None] = mapped_column(sa.Text)
    assigned_to_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="RESTRICT"))
    assigned_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    resolved_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="RESTRICT"))
    resolved_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    resolution_notes: Mapped[str | None] = mapped_column(sa.Text)
    escalation_level: Mapped[int] = mapped_column(default=0)
    escalated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))

    device: Mapped[Device | None] = relationship(lazy="joined")
    area: Mapped[MonitoredArea | None] = relationship(lazy="joined")
    site: Mapped[Site | None] = relationship(lazy="joined")

    @property
    def code(self) -> str:
        return f"ALT-{self.id:06d}"


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        sa.Index("ix_notifications_user_read", "user_id", "read_at"),
        sa.Index("ix_notifications_delivery", "channel", "delivery_status"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    alert_id: Mapped[int | None] = mapped_column(sa.ForeignKey("alerts.id", ondelete="CASCADE"))
    channel: Mapped[NotificationChannel] = mapped_column(enum_type(NotificationChannel, "notification_channel"))
    severity: Mapped[str] = mapped_column(sa.String(16))
    title: Mapped[str] = mapped_column(sa.String(300))
    message: Mapped[str] = mapped_column(sa.Text)
    link: Mapped[str | None] = mapped_column(sa.String(300))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    read_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    delivery_status: Mapped[DeliveryStatus] = mapped_column(
        enum_type(DeliveryStatus, "delivery_status"), default=DeliveryStatus.SENT
    )
    delivery_attempts: Mapped[int] = mapped_column(default=0)
    delivered_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(sa.Text)
