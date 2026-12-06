"""Calibration status computation (pure + a bulk query helper)."""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.calibration import CalibrationRecord
from app.models.enums import CalibrationStatus


def compute_status(due_on: date | None, today: date, due_soon_days: int) -> CalibrationStatus:
    if due_on is None:
        return CalibrationStatus.NOT_CALIBRATED
    if due_on < today:
        return CalibrationStatus.OVERDUE
    if (due_on - today).days <= due_soon_days:
        return CalibrationStatus.DUE_SOON
    return CalibrationStatus.VALID


def latest_records(db: Session, device_ids: list[int] | None = None) -> dict[int, CalibrationRecord]:
    """Latest calibration record per device (by calibration date, then id)."""
    ranked = select(
        CalibrationRecord.id,
        func.row_number().over(
            partition_by=CalibrationRecord.device_id,
            order_by=(CalibrationRecord.calibrated_on.desc(), CalibrationRecord.id.desc()),
        ).label("rn"),
    )
    if device_ids is not None:
        ranked = ranked.where(CalibrationRecord.device_id.in_(device_ids))
    sub = ranked.subquery()
    rows = db.execute(select(CalibrationRecord).join(sub, sub.c.id == CalibrationRecord.id).where(sub.c.rn == 1))
    return {r.device_id: r for r in rows.scalars()}
