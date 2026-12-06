"""In-app and email notifications.

In-app notifications are written immediately. Email notifications are queued with
``delivery_status=pending`` and sent by the worker when SMTP is configured; otherwise they are
not created (the UI shows email as unavailable). SMS/WhatsApp would be further channels.
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.timeutil import utcnow
from app.models.alert import Alert, Notification
from app.models.enums import AlertSeverity, DeliveryStatus, NotificationChannel, RoleName
from app.models.user import Role, User
from app.services import system_settings

log = logging.getLogger("app.notifications")

RECIPIENT_ROLES: dict[AlertSeverity, tuple[RoleName, ...]] = {
    AlertSeverity.CRITICAL: (RoleName.ADMIN, RoleName.OPERATOR, RoleName.QUALITY_MANAGER),
    AlertSeverity.WARNING: (RoleName.ADMIN, RoleName.OPERATOR, RoleName.QUALITY_MANAGER),
    AlertSeverity.INFO: (RoleName.ADMIN, RoleName.QUALITY_MANAGER),
}


def users_with_roles(db: Session, roles: tuple[RoleName, ...]) -> list[User]:
    return list(db.execute(
        select(User).join(Role).where(User.is_active.is_(True), Role.name.in_([r.value for r in roles]))
    ).scalars())


def notify(db: Session, alert: Alert, *, roles: tuple[RoleName, ...] | None = None, prefix: str = "") -> int:
    roles = roles or RECIPIENT_ROLES[alert.severity]
    settings = get_settings()
    email_enabled = settings.smtp_enabled and system_settings.get(db, "email_notifications_enabled")
    title = f"{prefix}{alert.title}"
    location = " / ".join(x for x in [alert.site.code if alert.site else None,
                                       alert.area.code if alert.area else None] if x)
    message = alert.description + (f" — {location}" if location else "")
    count = 0
    for user in users_with_roles(db, roles):
        db.add(Notification(user_id=user.id, alert_id=alert.id, channel=NotificationChannel.IN_APP,
                            severity=alert.severity.value, title=title, message=message,
                            link=f"/alerts/{alert.id}", delivery_status=DeliveryStatus.SENT, delivered_at=utcnow()))
        count += 1
        if email_enabled and user.email:
            db.add(Notification(user_id=user.id, alert_id=alert.id, channel=NotificationChannel.EMAIL,
                                severity=alert.severity.value, title=title, message=message,
                                link=f"/alerts/{alert.id}", delivery_status=DeliveryStatus.PENDING))
    db.flush()
    return count


def list_for_user(db: Session, user_id: int, unread_only: bool = False, limit: int = 50) -> list[Notification]:
    stmt = select(Notification).where(Notification.user_id == user_id,
                                      Notification.channel == NotificationChannel.IN_APP)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    return list(db.execute(stmt.order_by(Notification.id.desc()).limit(limit)).scalars())


def unread_count(db: Session, user_id: int) -> int:
    return db.execute(select(func.count()).select_from(Notification).where(
        Notification.user_id == user_id, Notification.channel == NotificationChannel.IN_APP,
        Notification.read_at.is_(None))).scalar_one()


def mark_read(db: Session, user_id: int, notification_id: int | None = None) -> None:
    stmt = update(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))
    if notification_id is not None:
        stmt = stmt.where(Notification.id == notification_id)
    db.execute(stmt.values(read_at=utcnow()))
    db.commit()


def dispatch_pending_emails(db: Session, batch: int = 50) -> int:
    """Send queued emails (worker job). Failures are retried up to SMTP_MAX_ATTEMPTS."""
    settings = get_settings()
    if not settings.smtp_enabled:
        return 0
    pending = list(db.execute(
        select(Notification).where(Notification.channel == NotificationChannel.EMAIL,
                                   Notification.delivery_status == DeliveryStatus.PENDING)
        .order_by(Notification.id).limit(batch).with_for_update(skip_locked=True).execution_options(populate_existing=True)
    ).scalars())
    if not pending:
        return 0
    sent = 0
    try:
        smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10)  # type: ignore[arg-type]
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password or "")
    except (OSError, smtplib.SMTPException) as exc:
        log.warning("SMTP unavailable", extra={"error": str(exc)})
        for n in pending:
            _failed(n, str(exc), settings.smtp_max_attempts)
        db.commit()
        return 0
    with smtp:
        for n in pending:
            user = db.get(User, n.user_id)
            if user is None or not user.email:
                n.delivery_status = DeliveryStatus.SKIPPED
                continue
            msg = EmailMessage()
            msg["From"] = settings.smtp_from
            msg["To"] = user.email
            msg["Subject"] = f"[ColdChain Guardian][{n.severity.upper()}] {n.title}"
            msg.set_content(f"{n.message}\n\nOpen: {settings.frontend_base_url}{n.link or ''}\n\n"
                            "This is an automated notification from ColdChain Guardian.")
            try:
                smtp.send_message(msg)
                n.delivery_status = DeliveryStatus.SENT
                n.delivered_at = utcnow()
                n.delivery_attempts += 1
                sent += 1
            except smtplib.SMTPException as exc:
                _failed(n, str(exc), settings.smtp_max_attempts)
    db.commit()
    return sent


def _failed(n: Notification, error: str, max_attempts: int) -> None:
    n.delivery_attempts += 1
    n.last_error = error[:500]
    if n.delivery_attempts >= max_attempts:
        n.delivery_status = DeliveryStatus.FAILED
