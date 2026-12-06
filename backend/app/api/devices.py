"""Device management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.serializers import device_out
from app.core.config import get_settings
from app.database.session import get_db
from app.models.enums import DeviceType
from app.schemas.common import Page
from app.schemas.devices import (
    AdminStateIn,
    AssignIn,
    CredentialIssueIn,
    CredentialOut,
    DeleteIn,
    DeviceEventOut,
    DeviceIn,
    DeviceOut,
    DeviceUpdate,
)
from app.security.dependencies import Principal, require
from app.security.permissions import P
from app.services import devices as device_service

router = APIRouter(prefix="/devices", tags=["devices"])
VIEW = require(P.MONITORING_VIEW)
MANAGE = require(P.DEVICE_MANAGE)


def _one(db: Session, device_id: int) -> DeviceOut:
    device = device_service.get_device(db, device_id)
    return device_out(device_service.build_views(db, [device])[0], db)


@router.get("", response_model=list[DeviceOut])
def list_devices(
    site_id: int | None = None,
    area_id: int | None = None,
    device_type: DeviceType | None = None,
    include_disabled: bool = True,
    q: str | None = Query(default=None, max_length=100),
    _: Principal = Depends(VIEW),
    db: Session = Depends(get_db),
) -> list[DeviceOut]:
    views = device_service.list_devices(db, site_id=site_id, area_id=area_id, device_type=device_type,
                                        include_disabled=include_disabled, search=q)
    return [device_out(v) for v in views]


@router.post("", response_model=DeviceOut, status_code=201)
def register_device(body: DeviceIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)) -> DeviceOut:
    device = device_service.register_device(db, p.actor, body.model_dump())
    return _one(db, device.id)


@router.get("/{device_id}", response_model=DeviceOut)
def get_device(device_id: int, _: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> DeviceOut:
    return _one(db, device_id)


@router.patch("/{device_id}", response_model=DeviceOut)
def update_device(device_id: int, body: DeviceUpdate, p: Principal = Depends(MANAGE),
                  db: Session = Depends(get_db)) -> DeviceOut:
    data = body.model_dump(exclude_unset=True)
    reason = data.pop("reason", None)
    device_service.update_device(db, p.actor, device_id, data, reason)
    return _one(db, device_id)


@router.post("/{device_id}/assign", response_model=DeviceOut)
def assign_device(device_id: int, body: AssignIn, p: Principal = Depends(MANAGE),
                  db: Session = Depends(get_db)) -> DeviceOut:
    device_service.assign_device(db, p.actor, device_id, body.area_id, body.reason)
    return _one(db, device_id)


@router.post("/{device_id}/admin-state", response_model=DeviceOut)
def set_admin_state(device_id: int, body: AdminStateIn, p: Principal = Depends(MANAGE),
                    db: Session = Depends(get_db)) -> DeviceOut:
    device_service.set_admin_state(db, p.actor, device_id, body.state, body.reason)
    return _one(db, device_id)


@router.delete("/{device_id}", status_code=204)
def delete_device(device_id: int, body: DeleteIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    device_service.delete_device(db, p.actor, device_id, body.reason)


@router.post("/{device_id}/credentials", response_model=CredentialOut, status_code=201)
def issue_credentials(device_id: int, body: CredentialIssueIn, p: Principal = Depends(require(P.DEVICE_CREDENTIALS)),
                      db: Session = Depends(get_db)) -> CredentialOut:
    credential, secret = device_service.issue_credentials(db, p.actor, device_id, body.reason)
    settings = get_settings()
    uid = credential.mqtt_username
    return CredentialOut(
        device_uid=uid, mqtt_username=uid, mqtt_password=secret,
        mqtt_host_hint=f"{settings.mqtt_host}:{settings.mqtt_port}",
        telemetry_topic=f"{settings.mqtt_topic_prefix}/{uid}/telemetry",
        status_topic=f"{settings.mqtt_topic_prefix}/{uid}/status",
        broker_provisioned=credential.broker_provisioned, issued_at=credential.created_at,
    )


@router.get("/{device_id}/events", response_model=Page[DeviceEventOut])
def device_events(device_id: int, limit: int = Query(default=50, ge=1, le=500), offset: int = Query(default=0, ge=0),
                  _: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> Page[DeviceEventOut]:
    rows, total = device_service.device_events(db, device_id, limit, offset)
    return Page(items=[DeviceEventOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)
