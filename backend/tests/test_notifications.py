"""Email notification queue + dispatch (with an in-memory SMTP double), in-app notifications."""

from __future__ import annotations

import smtplib

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models.alert import Notification
from app.models.enums import DeliveryStatus, NotificationChannel
from app.services import notifications, system_settings
from app.services.audit import Actor
from tests.factories import build_monitored_device, ok
from tests.helpers import Clock, make_processor, stream


class FakeSMTP:
    sent: list = []
    fail_connect = False

    def __init__(self, host, port, timeout=None):  # type: ignore[no-untyped-def]
        if FakeSMTP.fail_connect:
            raise OSError("connection refused")

    def starttls(self):  # type: ignore[no-untyped-def]
        pass

    def login(self, user, password):  # type: ignore[no-untyped-def]
        pass

    def send_message(self, msg):  # type: ignore[no-untyped-def]
        FakeSMTP.sent.append(msg)

    def __enter__(self):  # type: ignore[no-untyped-def]
        return self

    def __exit__(self, *exc):  # type: ignore[no-untyped-def]
        return False


@pytest.fixture
def smtp(monkeypatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("SMTP_HOST", "mail.test")
    get_settings.cache_clear()
    FakeSMTP.sent, FakeSMTP.fail_connect = [], False
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    yield FakeSMTP
    monkeypatch.delenv("SMTP_HOST")
    get_settings.cache_clear()


def _set_email(client, headers, username, email):  # type: ignore[no-untyped-def]
    users = ok(client.get("/api/v1/users", headers=headers))
    user = next(u for u in (users["items"] if isinstance(users, dict) else users) if u["username"] == username)
    ok(client.patch(f"/api/v1/users/{user['id']}", headers=headers, json={"email": email}))


def _raise_critical_alert(client, headers):  # type: ignore[no-untyped-def]
    build_monitored_device(client, headers, excursion_delay_seconds=60)
    clock = Clock()
    stream(make_processor(clock), clock, "TEMP-001", [9.0, 9.0, 9.0])


def test_no_email_queued_when_smtp_not_configured(client, admin_headers, db):
    _set_email(client, admin_headers, "admin", "admin@example.com")
    _raise_critical_alert(client, admin_headers)
    channels = {n.channel for n in db.execute(select(Notification)).scalars()}
    assert channels == {NotificationChannel.IN_APP}
    assert notifications.dispatch_pending_emails(db) == 0


def test_email_is_queued_and_dispatched(client, admin_headers, db, smtp):
    _set_email(client, admin_headers, "admin", "admin@example.com")
    _raise_critical_alert(client, admin_headers)
    queued = db.execute(select(Notification).where(Notification.channel == NotificationChannel.EMAIL)).scalars().all()
    assert len(queued) == 1 and queued[0].delivery_status == DeliveryStatus.PENDING
    assert notifications.dispatch_pending_emails(db) == 1
    assert len(smtp.sent) == 1
    msg = smtp.sent[0]
    assert msg["To"] == "admin@example.com" and "[CRITICAL]" in msg["Subject"]
    assert "/alerts/" in msg.get_content()
    db.expire_all()
    assert db.get(Notification, queued[0].id).delivery_status == DeliveryStatus.SENT
    assert notifications.dispatch_pending_emails(db) == 0  # nothing sent twice


def test_email_failures_are_retried_then_marked_failed(client, admin_headers, db, smtp):
    _set_email(client, admin_headers, "admin", "admin@example.com")
    _raise_critical_alert(client, admin_headers)
    smtp.fail_connect = True
    for _ in range(get_settings().smtp_max_attempts):
        notifications.dispatch_pending_emails(db)
    db.expire_all()
    n = db.execute(select(Notification).where(Notification.channel == NotificationChannel.EMAIL)).scalar_one()
    assert n.delivery_status == DeliveryStatus.FAILED and "connection refused" in n.last_error
    assert n.delivery_attempts == get_settings().smtp_max_attempts


def test_email_disabled_by_runtime_setting(client, admin_headers, db, smtp):
    system_settings.update(db, Actor.system("test"), {"email_notifications_enabled": False}, "mail relay migration")
    system_settings.invalidate_cache()
    _set_email(client, admin_headers, "admin", "admin@example.com")
    _raise_critical_alert(client, admin_headers)
    assert not db.execute(select(Notification).where(Notification.channel == NotificationChannel.EMAIL)).all()
