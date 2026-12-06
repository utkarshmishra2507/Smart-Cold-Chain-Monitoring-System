"""Excursions (environmental events + investigation workflow) and corrective actions."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, enum_type
from app.models.enums import (
    ConditionStatus,
    CorrectiveActionStatus,
    CorrectiveActionType,
    DetectionMode,
    Direction,
    ExcursionStatus,
    Metric,
    QualityDecision,
)

if TYPE_CHECKING:
    from app.models.device import Device
    from app.models.organization import MonitoredArea, Site


class Excursion(TimestampMixin, Base):
    __tablename__ = "excursions"
    __table_args__ = (
        sa.Index("ix_excursions_device_started", "device_id", "started_at"),
        sa.Index("ix_excursions_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(sa.ForeignKey("devices.id", ondelete="RESTRICT"))
    area_id: Mapped[int | None] = mapped_column(sa.ForeignKey("monitored_areas.id", ondelete="RESTRICT"))
    site_id: Mapped[int | None] = mapped_column(sa.ForeignKey("sites.id", ondelete="RESTRICT"))
    metric: Mapped[Metric] = mapped_column(enum_type(Metric, "excursion_metric"))
    direction: Mapped[Direction] = mapped_column(enum_type(Direction, "excursion_direction"))
    profile_version_id: Mapped[int | None] = mapped_column(
        sa.ForeignKey("monitoring_profile_versions.id", ondelete="RESTRICT")
    )
    limit_value: Mapped[float] = mapped_column(sa.Float)
    detection_mode: Mapped[DetectionMode] = mapped_column(
        enum_type(DetectionMode, "detection_mode"), default=DetectionMode.REAL_TIME
    )
    is_simulated: Mapped[bool] = mapped_column(default=False)

    # Environmental facts (maintained by the rules engine)
    started_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    detected_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    condition_status: Mapped[ConditionStatus] = mapped_column(
        enum_type(ConditionStatus, "condition_status"), default=ConditionStatus.ACTIVE
    )
    peak_value: Mapped[float] = mapped_column(sa.Float)
    temperature_min_c: Mapped[float | None] = mapped_column(sa.Float)
    temperature_max_c: Mapped[float | None] = mapped_column(sa.Float)
    humidity_min_rh: Mapped[float | None] = mapped_column(sa.Float)
    humidity_max_rh: Mapped[float | None] = mapped_column(sa.Float)
    reading_count: Mapped[int] = mapped_column(default=0)

    # Workflow
    status: Mapped[ExcursionStatus] = mapped_column(
        enum_type(ExcursionStatus, "excursion_status"), default=ExcursionStatus.OPEN
    )
    acknowledged_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="RESTRICT"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    acknowledgement_note: Mapped[str | None] = mapped_column(sa.Text)
    root_cause: Mapped[str | None] = mapped_column(sa.Text)
    investigation_notes: Mapped[str | None] = mapped_column(sa.Text)
    investigated_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="RESTRICT"))
    investigated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    resolved_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="RESTRICT"))
    resolved_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    resolution_summary: Mapped[str | None] = mapped_column(sa.Text)
    quality_decision: Mapped[QualityDecision | None] = mapped_column(enum_type(QualityDecision, "quality_decision"))
    quality_justification: Mapped[str | None] = mapped_column(sa.Text)
    quality_reviewed_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="RESTRICT"))
    quality_reviewed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    closed_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="RESTRICT"))
    closed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    closure_notes: Mapped[str | None] = mapped_column(sa.Text)

    device: Mapped[Device] = relationship(lazy="joined")
    area: Mapped[MonitoredArea | None] = relationship(lazy="joined")
    site: Mapped[Site | None] = relationship(lazy="joined")
    corrective_actions: Mapped[list[CorrectiveAction]] = relationship(
        back_populates="excursion", order_by="CorrectiveAction.id"
    )

    @property
    def code(self) -> str:
        return f"EXC-{self.id:06d}"


class CorrectiveAction(TimestampMixin, Base):
    __tablename__ = "corrective_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    excursion_id: Mapped[int] = mapped_column(sa.ForeignKey("excursions.id", ondelete="RESTRICT"), index=True)
    action_type: Mapped[CorrectiveActionType] = mapped_column(enum_type(CorrectiveActionType, "action_type"))
    description: Mapped[str] = mapped_column(sa.Text)
    assigned_to_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="RESTRICT"))
    due_date: Mapped[date | None] = mapped_column(sa.Date)
    status: Mapped[CorrectiveActionStatus] = mapped_column(
        enum_type(CorrectiveActionStatus, "action_status"), default=CorrectiveActionStatus.OPEN
    )
    completed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    completed_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="RESTRICT"))
    completion_notes: Mapped[str | None] = mapped_column(sa.Text)
    created_by_id: Mapped[int] = mapped_column(sa.ForeignKey("users.id", ondelete="RESTRICT"))

    excursion: Mapped[Excursion] = relationship(back_populates="corrective_actions")
