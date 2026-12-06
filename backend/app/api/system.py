"""System settings, system information/health and simulator control."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import get_settings
from app.core.timeutil import utcnow
from app.database.session import get_db
from app.models.settings import ServiceHeartbeat
from app.security.dependencies import Principal, get_principal, require
from app.security.permissions import P
from app.services import simulator_control, system_settings

router = APIRouter(tags=["system"])
WORKER_STALE_AFTER = timedelta(seconds=45)


class SettingsUpdate(BaseModel):
    changes: dict[str, Any] = Field(min_length=1)
    reason: str = Field(min_length=3, max_length=2000)


class SimulatorStartIn(BaseModel):
    scenario: str = Field(default="normal", max_length=40)
    interval_seconds: float | None = Field(default=None, ge=2, le=3600)


class ScenarioIn(BaseModel):
    scenario: str = Field(max_length=40)


@router.get("/settings")
def get_settings_values(_: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    values = system_settings.get_all(db)
    return {"items": [{"key": k, "value": values[k], "default": d.default, "description": d.description,
                       "type": d.kind.__name__, "minimum": d.minimum, "maximum": d.maximum}
                      for k, d in system_settings.SETTING_DEFINITIONS.items()]}


@router.put("/settings")
def update_settings(body: SettingsUpdate, p: Principal = Depends(require(P.SETTINGS_MANAGE)),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    system_settings.update(db, p.actor, body.changes, body.reason)
    return get_settings_values(p, db)


@router.get("/system/info")
def system_info(_: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    now = utcnow()
    hb = db.execute(select(ServiceHeartbeat).where(ServiceHeartbeat.name == "worker")).scalar_one_or_none()
    worker: dict[str, Any] = {"status": "unknown", "last_seen_at": None, "details": None}
    if hb is not None:
        worker = {"status": "running" if now - hb.last_seen_at < WORKER_STALE_AFTER else "stale",
                  "last_seen_at": hb.last_seen_at, "details": hb.details}
    timescale = db.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'timescaledb'")).scalar()
    hypertable = False
    if timescale:
        hypertable = bool(db.execute(text(
            "SELECT 1 FROM timescaledb_information.hypertables WHERE hypertable_name = 'sensor_readings'")).scalar())
    return {
        "application": "ColdChain Guardian", "version": __version__, "environment": settings.environment,
        "server_time": now,
        "worker": worker,
        "mqtt": {"host": settings.mqtt_host, "port": settings.mqtt_port, "tls": settings.mqtt_tls,
                 "device_authentication": settings.mqtt_device_auth_mode,
                 "topic_pattern": f"{settings.mqtt_topic_prefix}/{{device_id}}/telemetry"},
        "database": {"timescaledb": timescale, "sensor_readings_hypertable": hypertable},
        "email": {"configured": settings.smtp_enabled,
                  "enabled": settings.smtp_enabled and bool(system_settings.get(db, "email_notifications_enabled"))},
        "sms": {"configured": False, "note": "SMS/WhatsApp channels are not implemented in this MVP"},
        "simulator": {"configured": settings.simulator_enabled},
        "compliance_notice": ("Audit trail with tamper evidence for an MVP. Not validated or certified for "
                              "21 CFR Part 11 / EU GMP Annex 11; computerised-system validation is required "
                              "before GxP use."),
    }


@router.get("/simulator")
def simulator_status(_: Principal = Depends(require(P.SIMULATOR_CONTROL))) -> dict[str, Any]:
    return simulator_control.status()


@router.post("/simulator/devices/{device_id}/start")
def simulator_start(device_id: int, body: SimulatorStartIn, p: Principal = Depends(require(P.SIMULATOR_CONTROL)),
                    db: Session = Depends(get_db)) -> Any:
    return simulator_control.start(db, p.actor, device_id, body.scenario, body.interval_seconds)


@router.post("/simulator/devices/{device_id}/scenario")
def simulator_scenario(device_id: int, body: ScenarioIn, p: Principal = Depends(require(P.SIMULATOR_CONTROL)),
                       db: Session = Depends(get_db)) -> Any:
    return simulator_control.set_scenario(db, p.actor, device_id, body.scenario)


@router.post("/simulator/devices/{device_id}/stop")
def simulator_stop(device_id: int, p: Principal = Depends(require(P.SIMULATOR_CONTROL)),
                   db: Session = Depends(get_db)) -> Any:
    return simulator_control.stop(db, p.actor, device_id)
