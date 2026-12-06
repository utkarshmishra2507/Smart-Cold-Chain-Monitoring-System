"""Calibration documentation endpoints (records of external calibration)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.enums import CalibrationStatus
from app.schemas.calibration import CalibrationIn, CalibrationOut, CalibrationOverviewOut, CalibrationUpdate
from app.security.dependencies import Principal, require
from app.security.permissions import P
from app.services import calibration as svc

router = APIRouter(tags=["calibration"])
VIEW = require(P.CALIBRATION_VIEW)
MANAGE = require(P.CALIBRATION_MANAGE)


@router.get("/calibration", response_model=list[CalibrationOverviewOut])
def calibration_overview(status: CalibrationStatus | None = None, _: Principal = Depends(VIEW),
                         db: Session = Depends(get_db)) -> list[CalibrationOverviewOut]:
    return [CalibrationOverviewOut(
        device_id=r.device.id, device_uid=r.device.device_uid, device_name=r.device.name,
        area_code=r.device.area.code if r.device.area else None, is_simulated=r.device.is_simulated,
        status=r.status, days_until_due=r.days_until_due,
        latest=CalibrationOut.model_validate(r.latest) if r.latest else None,
    ) for r in svc.overview(db, status)]


@router.get("/devices/{device_id}/calibration-records", response_model=list[CalibrationOut])
def device_records(device_id: int, _: Principal = Depends(VIEW), db: Session = Depends(get_db)
                   ) -> list[CalibrationOut]:
    return [CalibrationOut.model_validate(r) for r in svc.records_for_device(db, device_id)]


@router.post("/devices/{device_id}/calibration-records", response_model=CalibrationOut, status_code=201)
def create_record(device_id: int, body: CalibrationIn, p: Principal = Depends(MANAGE),
                  db: Session = Depends(get_db)) -> CalibrationOut:
    return CalibrationOut.model_validate(svc.create_record(db, p.actor, device_id, body.model_dump()))


@router.patch("/calibration-records/{record_id}", response_model=CalibrationOut)
def correct_record(record_id: int, body: CalibrationUpdate, p: Principal = Depends(MANAGE),
                   db: Session = Depends(get_db)) -> CalibrationOut:
    changes = body.model_dump(exclude_unset=True, exclude={"reason"})
    return CalibrationOut.model_validate(svc.update_record(db, p.actor, record_id, changes, body.reason))
