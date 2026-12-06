"""Excursion investigation workflow, alert actions and notifications over the HTTP API (RBAC enforced)."""

from __future__ import annotations

from datetime import date, timedelta

from tests.factories import build_monitored_device, ok
from tests.helpers import Clock, make_processor, stream


def _raise_excursion(client, admin_headers, **profile):  # type: ignore[no-untyped-def]
    setup = build_monitored_device(client, admin_headers, excursion_delay_seconds=60, recovery_delay_seconds=60,
                                   **profile)
    clock = Clock()
    p = make_processor(clock)
    seq = stream(p, clock, "TEMP-001", [9.0, 9.4, 9.9])
    excursions = ok(client.get("/api/v1/excursions", headers=admin_headers))["items"]
    assert len(excursions) == 1
    return setup, excursions[0], (p, clock, seq)


def _recover(feed) -> None:  # type: ignore[no-untyped-def]
    p, clock, seq = feed
    stream(p, clock, "TEMP-001", [5.0, 5.0, 5.0], start_seq=seq)


def test_full_excursion_workflow_with_segregation_of_duties(client, admin_headers, make_user):
    operator = make_user("operator")
    qa = make_user("quality_manager")
    viewer = make_user("viewer")
    _, exc, feed = _raise_excursion(client, admin_headers)
    url = f"/api/v1/excursions/{exc['id']}"
    assert exc["condition_status"] == "active" and exc["status"] == "open" and exc["code"].startswith("EXC-")

    # viewer: read-only
    detail = ok(client.get(url, headers=viewer))
    assert detail["allowed_actions"] == [] and "does not determine whether any product is" in detail["disclaimer"]
    assert client.post(f"{url}/acknowledge", headers=viewer, json={}).status_code == 403

    # operator acknowledges → linked alert acknowledged too
    detail = ok(client.post(f"{url}/acknowledge", headers=operator, json={"note": "On my way to the cold room"}))
    assert detail["status"] == "acknowledged" and detail["acknowledged_by"].endswith("(operator_user)")
    assert detail["alerts"][0]["status"] == "acknowledged"
    assert client.post(f"{url}/acknowledge", headers=operator, json={}).status_code == 422  # not twice

    # investigation + corrective action while the condition is still active
    detail = ok(client.post(f"{url}/investigation", headers=operator, json={
        "root_cause": "Door left ajar during restocking", "investigation_notes": "Gasket intact"}))
    assert detail["status"] == "under_investigation"
    detail = ok(client.post(f"{url}/corrective-actions", headers=operator, json={
        "action_type": "immediate", "description": "Closed the door, moved stock to backup fridge",
        "due_date": date.today().isoformat()}), 201)
    action_id = detail["corrective_actions"][0]["id"]
    r = client.post(f"{url}/resolve", headers=operator, json={"summary": "Done"})
    assert r.status_code == 422 and "not recovered" in r.json()["detail"]

    _recover(feed)
    ok(client.post(f"/api/v1/excursions/corrective-actions/{action_id}", headers=operator,
                   json={"status": "completed", "notes": "Verified temperature back in range"}))
    assert "resolve" in ok(client.get(url, headers=operator))["allowed_actions"]
    # QA may not perform the operator's resolve step (no permission) …
    assert client.post(f"{url}/resolve", headers=qa, json={"summary": "x" * 10}).status_code == 403
    detail = ok(client.post(f"{url}/resolve", headers=operator, json={"summary": "Door procedure re-briefed"}))
    assert detail["status"] == "resolved" and detail["condition_status"] == "recovered"

    # … and neither operator nor admin may make the quality decision or close
    decision = {"decision": "release_no_impact", "justification": "Stability data supports 30 min at 10 °C"}
    for headers in (operator, admin_headers):
        assert client.post(f"{url}/quality-decision", headers=headers, json=decision).status_code == 403
        assert client.post(f"{url}/close", headers=headers, json={}).status_code == 403
    assert ok(client.get(url, headers=admin_headers))["allowed_actions"] == []
    r = client.post(f"{url}/close", headers=qa, json={})
    assert r.status_code == 422 and "quality decision" in r.json()["detail"]
    assert ok(client.get(url, headers=qa))["allowed_actions"] == ["record_quality_decision",
                                                                  "return_to_investigation"]
    detail = ok(client.post(f"{url}/quality-decision", headers=qa, json=decision))
    assert detail["quality_decision"] == "release_no_impact" and detail["quality_reviewed_by"].endswith("(quality_manager_user)")
    detail = ok(client.post(f"{url}/close", headers=qa, json={"closure_notes": "Closed after review"}))
    assert detail["status"] == "closed" and detail["closed_by"].endswith("(quality_manager_user)")
    assert detail["alerts"][0]["status"] == "resolved"
    actions = [ev["action"] for ev in detail["timeline"]]
    for expected in ["excursion.created", "alert.raised", "excursion.acknowledged", "excursion.investigation_recorded",
                     "excursion.corrective_action_added", "excursion.recovered", "excursion.corrective_action_completed",
                     "excursion.resolved", "excursion.quality_decision_recorded", "alert.resolved", "excursion.closed"]:
        assert expected in actions, expected
    assert actions.index("excursion.acknowledged") < actions.index("excursion.closed")
    # closed is final
    assert client.post(f"{url}/investigation", headers=operator, json={"root_cause": "again"}).status_code == 422
    verify = ok(client.get("/api/v1/audit-events/verify", headers=admin_headers))
    assert verify["valid"] is True


def test_quality_manager_can_return_to_investigation(client, admin_headers, make_user):
    operator = make_user("operator")
    qa = make_user("quality_manager")
    _, exc, feed = _raise_excursion(client, admin_headers)
    url = f"/api/v1/excursions/{exc['id']}"
    ok(client.post(f"{url}/acknowledge", headers=operator, json={}))
    ok(client.post(f"{url}/investigation", headers=operator, json={"root_cause": "Compressor fault"}))
    ok(client.post(f"{url}/corrective-actions", headers=operator,
                   json={"action_type": "corrective", "description": "Service call"}), 201)
    _recover(feed)
    ok(client.post(f"{url}/resolve", headers=operator, json={"summary": "Serviced"}))
    r = client.post(f"{url}/return-to-investigation", headers=qa, json={"reason": "Attach the service report"})
    assert ok(r)["status"] == "under_investigation"
    timeline = ok(client.get(url, headers=qa))["timeline"]
    returned = next(e for e in timeline if e["action"] == "excursion.returned_to_investigation")
    assert returned["reason"] == "Attach the service report"


def test_resolve_requires_root_cause_and_corrective_action(client, admin_headers, make_user):
    operator = make_user("operator")
    _, exc, feed = _raise_excursion(client, admin_headers)
    url = f"/api/v1/excursions/{exc['id']}"
    ok(client.post(f"{url}/acknowledge", headers=operator, json={}))
    ok(client.post(f"{url}/investigation", headers=operator, json={"root_cause": "Unknown yet"}))
    _recover(feed)
    r = client.post(f"{url}/resolve", headers=operator, json={"summary": "nothing done"})
    assert r.status_code == 422 and "corrective action" in r.json()["detail"]


def test_alert_actions_assign_and_resolve(client, admin_headers, make_user):
    operator = make_user("operator")
    viewer = make_user("viewer")
    build_monitored_device(client, admin_headers)
    clock = Clock()
    p = make_processor(clock)
    seq = stream(p, clock, "TEMP-001", [5.0], battery_percentage=10)
    alert = ok(client.get("/api/v1/alerts", headers=viewer))["items"][0]
    assert alert["category"] == "low_battery" and alert["is_active"] and alert["location"]["area_code"]
    counts = ok(client.get("/api/v1/alerts/counts", headers=viewer))
    assert counts["open"] == 1 and counts["active_warning"] == 1
    url = f"/api/v1/alerts/{alert['id']}"
    assert client.post(f"{url}/acknowledge", headers=viewer, json={}).status_code == 403
    users = ok(client.get("/api/v1/users", headers=admin_headers))
    users = users["items"] if isinstance(users, dict) else users
    viewer_id = next(u["id"] for u in users if u["username"] == "viewer_user")
    operator_id = next(u["id"] for u in users if u["username"] == "operator_user")
    assert client.post(f"{url}/assign", headers=operator, json={"user_id": viewer_id}).status_code == 422
    assert ok(client.post(f"{url}/assign", headers=operator, json={"user_id": operator_id}))["assigned_to"]
    assert ok(client.post(f"{url}/acknowledge", headers=operator, json={"note": "Battery ordered"}))["status"] \
        == "acknowledged"
    r = client.post(f"{url}/resolve", headers=operator, json={"notes": "Replaced"})
    assert r.status_code == 422 and "still active" in r.json()["detail"]
    stream(p, clock, "TEMP-001", [5.0], start_seq=seq, battery_percentage=100)
    resolved = ok(client.post(f"{url}/resolve", headers=operator, json={"notes": "Battery replaced"}))
    assert resolved["status"] == "resolved" and resolved["resolved_by"].endswith("(operator_user)")
    assert ok(client.get("/api/v1/alerts", headers=viewer, params={"status": ["resolved"]}))["total"] == 1
    assert ok(client.get("/api/v1/alerts", headers=viewer, params={"active_only": True}))["total"] == 0


def test_notifications_are_per_user(client, admin_headers, make_user):
    operator = make_user("operator")
    viewer = make_user("viewer")
    _raise_excursion(client, admin_headers)
    mine = ok(client.get("/api/v1/notifications", headers=operator))
    assert mine["unread"] == 1 and mine["email_enabled"] is False
    assert mine["items"][0]["link"].startswith("/alerts/")
    assert ok(client.get("/api/v1/notifications", headers=viewer))["unread"] == 0  # viewers are not paged
    nid = mine["items"][0]["id"]
    # another user cannot mark my notification as read
    assert client.post(f"/api/v1/notifications/{nid}/read", headers=admin_headers).status_code == 204
    assert ok(client.get("/api/v1/notifications", headers=operator))["unread"] == 1
    assert client.post(f"/api/v1/notifications/{nid}/read", headers=operator).status_code == 204
    assert ok(client.get("/api/v1/notifications", headers=operator))["unread"] == 0


def test_excursion_list_filters(client, admin_headers):
    _, exc, _ = _raise_excursion(client, admin_headers)
    q = lambda **params: ok(client.get("/api/v1/excursions", headers=admin_headers, params=params))["total"]  # noqa: E731
    assert q(status=["open"]) == 1 and q(status=["closed"]) == 0
    assert q(condition="active") == 1 and q(metric="humidity") == 0
    assert q(date_from=(date.today() + timedelta(days=2)).isoformat() + "T00:00:00Z") == 1  # still active
    assert q(date_to="2000-01-01T00:00:00Z") == 0
