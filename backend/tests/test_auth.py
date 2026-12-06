from __future__ import annotations

from sqlalchemy import select

from app.models.audit import AuditEvent
from tests.conftest import ADMIN_PASSWORD, DEFAULT_PASSWORD, login


def test_login_success_returns_token_and_permissions(client):
    response = client.post("/api/v1/auth/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["role"]["name"] == "admin"
    assert "user.manage" in body["user"]["permissions"]
    assert "excursion.quality_decision" not in body["user"]["permissions"]  # segregation of duties


def test_login_failure_is_generic_for_unknown_user_and_bad_password(client):
    bad_pw = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong-password"})
    unknown = client.post("/api/v1/auth/login", json={"username": "nobody", "password": "wrong-password"})
    assert bad_pw.status_code == unknown.status_code == 401
    assert bad_pw.json()["detail"] == unknown.json()["detail"] == "Invalid username or password"


def test_protected_route_requires_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_account_lockout_after_repeated_failures(client):
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json={"username": "admin", "password": "nope"}).status_code == 401
    locked = client.post("/api/v1/auth/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    assert locked.status_code == 401
    assert locked.json()["code"] == "account_locked"


def test_failed_login_rate_limit_per_ip(client):
    statuses = [
        client.post("/api/v1/auth/login", json={"username": f"user{i}", "password": "x"}).status_code
        for i in range(32)
    ]
    assert statuses[0] == 401 and statuses[-1] == 429


def test_successful_logins_are_not_rate_limited(client):
    for _ in range(15):
        assert client.post("/api/v1/auth/login",
                           json={"username": "admin", "password": ADMIN_PASSWORD}).status_code == 200


def test_logout_revokes_session(client, admin_headers):
    assert client.get("/api/v1/auth/me", headers=admin_headers).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=admin_headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=admin_headers).status_code == 401


def test_change_password_policy_and_success(client, make_user):
    headers = make_user("operator", "op1")
    weak = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": DEFAULT_PASSWORD, "new_password": "short"},
    )
    assert weak.status_code == 422
    assert weak.json()["code"] == "password_policy"
    wrong_current = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": "not-it", "new_password": "An0ther!Strong-Pass"},
    )
    assert wrong_current.status_code == 422
    ok = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": DEFAULT_PASSWORD, "new_password": "An0ther!Strong-Pass"},
    )
    assert ok.status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200  # current session kept
    login(client, "op1", "An0ther!Strong-Pass")


def test_deactivated_user_token_and_login_rejected(client, admin_headers, make_user):
    headers = make_user("viewer", "viewer1")
    users = client.get("/api/v1/users", headers=admin_headers).json()
    viewer_id = next(u["id"] for u in users if u["username"] == "viewer1")
    response = client.post(f"/api/v1/users/{viewer_id}/deactivate", headers=admin_headers,
                           json={"reason": "left the company"})
    assert response.status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    again = client.post("/api/v1/auth/login", json={"username": "viewer1", "password": DEFAULT_PASSWORD})
    assert again.status_code == 401


def test_login_activity_is_audited_without_secrets(client, db):
    client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    client.post("/api/v1/auth/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    actions = db.execute(select(AuditEvent.action).order_by(AuditEvent.id)).scalars().all()
    assert "auth.login_failed" in actions and "auth.login" in actions
    for event in db.execute(select(AuditEvent)).scalars():
        blob = str(event.new_value) + str(event.previous_value)
        assert ADMIN_PASSWORD not in blob and "argon2" not in blob
