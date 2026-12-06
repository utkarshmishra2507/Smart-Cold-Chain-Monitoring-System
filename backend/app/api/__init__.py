"""API router aggregation."""

from fastapi import APIRouter

from app.api import (
    alerts,
    audit,
    auth,
    calibration,
    devices,
    excursions,
    monitoring,
    profiles,
    reports,
    sites,
    system,
    users,
)

router = APIRouter()
router.include_router(auth.router)
router.include_router(users.router)
router.include_router(sites.router)
router.include_router(profiles.router)
router.include_router(devices.router)
router.include_router(monitoring.router)
router.include_router(alerts.router)
router.include_router(excursions.router)
router.include_router(calibration.router)
router.include_router(reports.router)
router.include_router(audit.router)
router.include_router(system.router)
