from __future__ import annotations

from sqlalchemy import select

from app.models.audit import AuditEvent
from tests.conftest import DEFAULT_PASSWORD


def _user_id(client, headers, username):
    return next(u["id"] for u in client.get("/api/v1/users", headers=headers).json() if u["username"] == username)


def test_admin_creates_user_and_duplicate_rejected(client, admin_headers):
    payload = {"username": "qm1", "full_name": "Quality One", "role": "quality_manager",
               "password": DEFAULT_PASSWORD, "email": "qm1@example.com"}
    created = client.post("/api/v1/users", headers=admin_headers, json=payload)
    assert created.status_code == 201
    assert created.json()["role"]["name"] == "quality_manager"
    assert "password_hash" not in created.json()
    dup = client.post("/api/v1/users", headers=admin_headers, json=payload)
    assert dup.status_code == 409


def test_weak_password_rejected(client, admin_headers):
    response = client.post("/api/v1/users", headers=admin_headers, json={
        "username": "weak", "full_name": "Weak", "role": "viewer", "password": "password123"})
    assert response.status_code == 422


def test_non_admin_cannot_manage_users(client, make_user):
    for role in ("operator", "quality_manager", "viewer"):
        headers = make_user(role)
        assert client.get("/api/v1/users", headers=headers).status_code == 403
        response = client.post("/api/v1/users", headers=headers, json={
            "username": f"x{role}", "full_name": "X", "role": "admin", "password": DEFAULT_PASSWORD})
        assert response.status_code == 403


def test_role_change_revokes_sessions_and_is_audited(client, admin_headers, make_user, db):
    headers = make_user("viewer", "viewer2")
    uid = _user_id(client, admin_headers, "viewer2")
    response = client.patch(f"/api/v1/users/{uid}", headers=admin_headers,
                            json={"role": "operator", "reason": "promotion"})
    assert response.status_code == 200 and response.json()["role"]["name"] == "operator"
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    event = db.execute(select(AuditEvent).where(AuditEvent.action == "user.updated")).scalar_one()
    assert event.previous_value == {"role_name": "viewer"} and event.new_value == {"role_name": "operator"}
    assert event.reason == "promotion"


def test_cannot_deactivate_self_or_demote_last_admin(client, admin_headers):
    admin_id = _user_id(client, admin_headers, "admin")
    assert client.post(f"/api/v1/users/{admin_id}/deactivate", headers=admin_headers,
                       json={"reason": "test"}).status_code == 422
    assert client.patch(f"/api/v1/users/{admin_id}", headers=admin_headers,
                        json={"role": "viewer"}).status_code == 422


def test_password_reset_forces_change(client, admin_headers, make_user):
    make_user("operator", "op9")
    uid = _user_id(client, admin_headers, "op9")
    response = client.post(f"/api/v1/users/{uid}/reset-password", headers=admin_headers,
                           json={"new_password": "Reset!Passw0rd-77", "reason": "forgotten"})
    assert response.status_code == 200 and response.json()["must_change_password"] is True


def test_cli_reset_password_recovers_access_and_is_audited(client, admin_headers, monkeypatch, capsys):
    import io

    from app import cli

    # Weak password: refused, nothing changed.
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    assert cli.main(["reset-password", "--username", "admin", "--reason", "locked out"]) == 1
    monkeypatch.setattr("sys.stdin", io.StringIO("Recovery!Passw0rd-77\n"))
    assert cli.main(["reset-password", "--username", "nobody", "--reason", "locked out"]) == 1
    monkeypatch.setattr("sys.stdin", io.StringIO("Recovery!Passw0rd-77\n"))
    assert cli.main(["reset-password", "--username", "admin", "--reason", "all admins locked out"]) == 0
    out = capsys.readouterr()
    assert "Recovery!Passw0rd-77" not in out.out + out.err

    # Existing sessions are revoked; the new password works and must be changed.
    assert client.get("/api/v1/auth/me", headers=admin_headers).status_code == 401
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "Recovery!Passw0rd-77"})
    assert r.status_code == 200 and r.json()["user"]["must_change_password"] is True
    token = {"Authorization": f"Bearer {r.json()['access_token']}"}
    events = client.get("/api/v1/audit-events", headers=token, params={"action": "user.password_reset"}).json()
    assert [(e["actor_name"], e["reason"]) for e in events["items"]] == [("cli", "all admins locked out")]
