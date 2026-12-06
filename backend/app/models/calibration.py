"""Calibration records (documentation of external calibration — the app does not calibrate)."""

from __future__ import annotations

from datetime import date
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, enum_type
from app.models.enums import CalibrationResult


class CalibrationRecord(TimestampMixin, Base):
    __tablename__ = "calibration_records"
    __table_args__ = (
        sa.Index("ix_calibration_device_date", "device_id", "calibrated_on"),
        sa.CheckConstraint("due_on > calibrated_on", name="due_after_calibration"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(sa.ForeignKey("devices.id", ondelete="RESTRICT"))
    calibrated_on: Mapped[date] = mapped_column(sa.Date)
    due_on: Mapped[date] = mapped_column(sa.Date)
    provider: Mapped[str] = mapped_column(sa.String(200))
    certificate_reference: Mapped[str] = mapped_column(sa.String(120))
    result: Mapped[CalibrationResult] = mapped_column(enum_type(CalibrationResult, "calibration_result"))
    accuracy: Mapped[str | None] = mapped_column(sa.String(120))
    # [{"reference_c": 5.0, "measured_c": 5.2, "error_c": 0.2}, ...]
    measurement_results: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    notes: Mapped[str | None] = mapped_column(sa.Text)
    created_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    updated_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
