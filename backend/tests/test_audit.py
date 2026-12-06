from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.services.audit import verify_chain


def test_audit_chain_is_valid_after_activity(client, admin_headers, make_user, db):
    make_user("operator")
    result = verify_chain(db)
    assert result.valid and result.checked >= 3


def test_audit_events_cannot_be_updated_or_deleted(client, admin_headers, db):
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE audit_events SET action = 'tampered'"))
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("DELETE FROM audit_events"))
    db.rollback()


def test_tampering_is_detected_by_hash_chain(client, admin_headers, make_user, db):
    make_user("viewer")
    # Simulate a privileged attacker bypassing the trigger (superuser only).
    db.execute(text("SET session_replication_role = replica"))
    db.execute(text("UPDATE audit_events SET reason = 'edited' WHERE id = 2"))
    db.execute(text("SET session_replication_role = DEFAULT"))
    db.commit()
    result = verify_chain(db)
    assert not result.valid and result.first_invalid_id == 2


def test_audit_api_requires_permission_and_verifies(client, admin_headers, make_user):
    operator = make_user("operator")
    assert client.get("/api/v1/audit-events", headers=operator).status_code == 403
    listing = client.get("/api/v1/audit-events", headers=admin_headers)
    assert listing.status_code == 200 and listing.json()["total"] >= 1
    verify = client.get("/api/v1/audit-events/verify", headers=admin_headers)
    assert verify.status_code == 200 and verify.json()["valid"] is True
