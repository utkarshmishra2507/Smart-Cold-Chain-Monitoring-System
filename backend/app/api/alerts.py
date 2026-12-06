"""Alert endpoints and in-app notifications."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import alerts_out
from app.core.config import get_settings
from app.database.session import get_db
from app.models.alert import Alert
from app.models.enums import AlertCategory, AlertSeverity, AlertStatus
from app.schemas.alerts import (
    AlertAckIn,
    AlertAssignIn,
    AlertCounts,
    AlertOut,
    AlertResolveIn,
    NotificationList,
    NotificationOut,
)
from app.schemas.common import Page
from app.security.dependencies import Principal, get_principal, require
from app.security.permissions import P
from app.services import alerts as alert_service
from app.services import notifications, system_settings

router = APIRouter(tags=["alerts"])
VIEW = require(P.ALERT_VIEW)


@router.get("/alerts", response_model=Page[AlertOut])
def list_alerts(
    status: list[AlertStatus] | None = Query(default=None),
    severity: AlertSeverity | None = None,
    category: AlertCategory | None = None,
    device_id: int | None = None,
    site_id: int | None = None,
    area_id: int | None = None,
    excursion_id: int | None = None,
    active_only: bool = False,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: Principal = Depends(VIEW),
    db: Session = Depends(get_db),
) -> Page[AlertOut]:
    f = alert_service.AlertFilter(status, severity, category, device_id, site_id, area_id, excursion_id,
                                  active_only, date_from, date_to)
    rows, total = alert_service.search(db, f, limit, offset)
    return Page(items=alerts_out(db, rows), total=total, limit=limit, offset=offset)


@router.get("/alerts/counts", response_model=AlertCounts)
def alert_counts(_: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> AlertCounts:
    def count(*conditions) -> int:  # type: ignore[no-untyped-def]
        return db.execute(select(func.count()).select_from(Alert).where(*conditions)).scalar_one()

    unresolved = Alert.status != AlertStatus.RESOLVED
    return AlertCounts(
        open=count(Alert.status == AlertStatus.OPEN),
        acknowledged=count(Alert.status == AlertStatus.ACKNOWLEDGED),
        active_critical=count(unresolved, Alert.is_active, Alert.severity == AlertSeverity.CRITICAL),
        active_warning=count(unresolved, Alert.is_active, Alert.severity == AlertSeverity.WARNING),
        active_info=count(unresolved, Alert.is_active, Alert.severity == AlertSeverity.INFO),
    )


@router.get("/alerts/{alert_id}", response_model=AlertOut)
def get_alert(alert_id: int, _: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> AlertOut:
    return alerts_out(db, [alert_service.get_alert(db, alert_id)])[0]


@router.post("/alerts/{alert_id}/acknowledge", response_model=AlertOut)
def acknowledge(alert_id: int, body: AlertAckIn, p: Principal = Depends(require(P.ALERT_ACKNOWLEDGE)),
                db: Session = Depends(get_db)) -> AlertOut:
    return alerts_out(db, [alert_service.acknowledge(db, p.actor, alert_id, body.note)])[0]


@router.post("/alerts/{alert_id}/assign", response_model=AlertOut)
def assign(alert_id: int, body: AlertAssignIn, p: Principal = Depends(require(P.ALERT_ACKNOWLEDGE)),
           db: Session = Depends(get_db)) -> AlertOut:
    return alerts_out(db, [alert_service.assign(db, p.actor, alert_id, body.user_id)])[0]


@router.post("/alerts/{alert_id}/resolve", response_model=AlertOut)
def resolve(alert_id: int, body: AlertResolveIn, p: Principal = Depends(require(P.ALERT_RESOLVE)),
            db: Session = Depends(get_db)) -> AlertOut:
    return alerts_out(db, [alert_service.resolve(db, p.actor, alert_id, body.notes)])[0]


# --- notifications (always the caller's own) --------------------------------------------------------

@router.get("/notifications", response_model=NotificationList)
def my_notifications(unread_only: bool = False, limit: int = Query(default=50, ge=1, le=200),
                     p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> NotificationList:
    items = notifications.list_for_user(db, p.user.id, unread_only, limit)
    email_enabled = get_settings().smtp_enabled and bool(system_settings.get(db, "email_notifications_enabled"))
    return NotificationList(items=[NotificationOut.model_validate(n) for n in items],
                            unread=notifications.unread_count(db, p.user.id), email_enabled=email_enabled)


@router.post("/notifications/{notification_id}/read", status_code=204)
def mark_read(notification_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> None:
    notifications.mark_read(db, p.user.id, notification_id)


@router.post("/notifications/read-all", status_code=204)
def mark_all_read(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> None:
    notifications.mark_read(db, p.user.id)
