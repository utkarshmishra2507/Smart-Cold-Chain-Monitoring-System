"""Authorisation sweep over the whole API surface (generated from the OpenAPI schema).

Guards against a new endpoint being added without a permission check: every mutating endpoint
must reject anonymous callers (401) and the read-only Viewer role (403).
"""

from __future__ import annotations

import re

from app.main import create_app

# Mutations any authenticated user may perform on their *own* account/session/inbox.
SELF_SERVICE = {
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/auth/change-password"),
    ("POST", "/api/v1/notifications/{notification_id}/read"),
    ("POST", "/api/v1/notifications/read-all"),
}
# Read endpoints restricted beyond "authenticated" (viewer must get 403).
# (The role catalogue /api/v1/roles is deliberately readable by every authenticated user: it only
#  contains the documented role names, descriptions and permission codes.)
RESTRICTED_READS = {
    "/api/v1/users", "/api/v1/users/{user_id}", "/api/v1/users/assignable", "/api/v1/audit-events",
    "/api/v1/audit-events/verify", "/api/v1/simulator", "/api/v1/reports/{report_type}",
}


def _endpoints():  # type: ignore[no-untyped-def]
    spec = create_app().openapi()
    for path, methods in spec["paths"].items():
        for method in methods:
            yield method.upper(), path


def _concrete(path: str) -> str:
    path = path.replace("{report_type}", "audit")
    return re.sub(r"\{[^}]+\}", "1", path)


def test_sweep_covers_the_api():
    endpoints = list(_endpoints())
    mutating = [e for e in endpoints if e[0] != "GET"]
    assert len(endpoints) > 60 and len(mutating) > 35


def test_every_endpoint_requires_authentication(client):
    for method, path in _endpoints():
        if not path.startswith("/api/v1/") or (method, path) == ("POST", "/api/v1/auth/login"):
            continue  # /health and /health/ready are public liveness/readiness probes
        r = client.request(method, _concrete(path), json={})
        assert r.status_code == 401, f"{method} {path} → {r.status_code}"


def test_viewer_cannot_mutate_anything(client, make_user):
    viewer = make_user("viewer")
    checked = 0
    for method, path in _endpoints():
        if method == "GET" or (method, path) in SELF_SERVICE:
            continue
        r = client.request(method, _concrete(path), headers=viewer, json={})
        assert r.status_code == 403, f"viewer {method} {path} → {r.status_code}: {r.text[:150]}"
        checked += 1
    assert checked > 35


def test_viewer_restricted_reads(client, make_user):
    viewer = make_user("viewer")
    for path in RESTRICTED_READS:
        r = client.get(_concrete(path), headers=viewer)
        assert r.status_code == 403, f"viewer GET {path} → {r.status_code}"


def test_operator_cannot_administer(client, make_user):
    operator = make_user("operator")
    admin_only = [
        ("POST", "/api/v1/users"), ("POST", "/api/v1/sites"), ("POST", "/api/v1/devices"),
        ("POST", "/api/v1/devices/1/credentials"), ("POST", "/api/v1/profiles"), ("PUT", "/api/v1/settings"),
        ("POST", "/api/v1/simulator/devices/1/start"), ("POST", "/api/v1/devices/1/calibration-records"),
        ("POST", "/api/v1/excursions/1/quality-decision"), ("POST", "/api/v1/excursions/1/close"),
    ]
    for method, path in admin_only:
        r = client.request(method, path, headers=operator, json={})
        assert r.status_code == 403, f"operator {method} {path} → {r.status_code}"


def test_assignable_users_directory(client, make_user):
    operator = make_user("operator")
    make_user("viewer")
    people = client.get("/api/v1/users/assignable", headers=operator).json()
    assert {p["username"] for p in people} == {"admin", "operator_user"}  # viewers are not assignable
    assert set(people[0]) == {"id", "username", "full_name", "role"}  # no e-mail / account details
