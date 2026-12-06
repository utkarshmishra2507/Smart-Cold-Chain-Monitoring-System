"""Central audit trail.

Every state-changing service call records an audit event in the *same* database transaction
as the change, so a change cannot be committed without its audit record (and vice versa).

Events form a SHA-256 hash chain: ``hash = SHA256(prev_hash || canonical_json(event))``. Inserts
are serialised with a transaction-scoped advisory lock so the chain order equals the id order.
This makes tampering *detectable* (``verify_chain``) but is not a substitute for WORM storage,
database privilege separation or a validated system (see known-limitations.md).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models.audit import AuditEvent
from app.models.enums import ActorType

AUDIT_LOCK_KEY = 7_241_001


@dataclass(frozen=True)
class Actor:
    type: ActorType
    user_id: int | None
    name: str
    ip_address: str | None = None
    request_id: str | None = None

    @classmethod
    def system(cls, name: str = "system") -> Actor:
        return cls(type=ActorType.SYSTEM, user_id=None, name=name)


def to_jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        items = [to_jsonable(v) for v in value]
        return sorted(items, key=str) if isinstance(value, set) else items
    return str(value)


def snapshot(obj: Any, fields: list[str] | tuple[str, ...]) -> dict[str, Any]:
    return {f: to_jsonable(getattr(obj, f)) for f in fields}


def changed_fields(before: dict[str, Any], after: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    keys = [k for k in after if before.get(k) != after.get(k)]
    return {k: before.get(k) for k in keys}, {k: after.get(k) for k in keys}


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _hash_payload(event: AuditEvent) -> dict[str, Any]:
    return {
        "occurred_at": event.occurred_at.astimezone(timezone.utc).isoformat(),
        "actor_type": to_jsonable(event.actor_type),
        "actor_user_id": event.actor_user_id,
        "actor_name": event.actor_name,
        "action": event.action,
        "entity_type": event.entity_type,
        "entity_id": event.entity_id,
        "entity_label": event.entity_label,
        "previous_value": event.previous_value,
        "new_value": event.new_value,
        "reason": event.reason,
        "prev_hash": event.prev_hash,
    }


def compute_hash(event: AuditEvent) -> str:
    return hashlib.sha256(_canonical(_hash_payload(event)).encode("utf-8")).hexdigest()


def record(
    db: Session,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: Any = None,
    *,
    entity_label: str | None = None,
    previous: dict[str, Any] | None = None,
    new: dict[str, Any] | None = None,
    reason: str | None = None,
) -> AuditEvent:
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": AUDIT_LOCK_KEY})
    prev_hash = db.execute(select(AuditEvent.hash).order_by(AuditEvent.id.desc()).limit(1)).scalar()
    # Normalise through JSON so the hashed form equals what JSONB returns on read.
    previous_json = json.loads(_canonical(to_jsonable(previous))) if previous is not None else None
    new_json = json.loads(_canonical(to_jsonable(new))) if new is not None else None
    event = AuditEvent(
        occurred_at=utcnow(),
        actor_type=actor.type,
        actor_user_id=actor.user_id,
        actor_name=actor.name[:120],
        action=action,
        entity_type=entity_type,
        entity_id=None if entity_id is None else str(entity_id),
        entity_label=entity_label[:200] if entity_label else None,
        previous_value=previous_json,
        new_value=new_json,
        reason=reason,
        ip_address=actor.ip_address,
        request_id=actor.request_id,
        prev_hash=prev_hash,
    )
    event.hash = compute_hash(event)
    db.add(event)
    db.flush()
    return event


@dataclass
class ChainVerification:
    valid: bool
    checked: int
    first_invalid_id: int | None = None
    problem: str | None = None


def verify_chain(db: Session, batch_size: int = 2000) -> ChainVerification:
    prev_hash: str | None = None
    checked = 0
    last_id = 0
    while True:
        rows = (
            db.execute(select(AuditEvent).where(AuditEvent.id > last_id).order_by(AuditEvent.id).limit(batch_size))
            .scalars()
            .all()
        )
        if not rows:
            break
        for event in rows:
            if event.prev_hash != prev_hash:
                return ChainVerification(False, checked, event.id, "prev_hash does not match preceding event")
            if compute_hash(event) != event.hash:
                return ChainVerification(False, checked, event.id, "event content does not match its hash")
            prev_hash = event.hash
            checked += 1
            last_id = event.id
        db.expunge_all()
    return ChainVerification(True, checked)
