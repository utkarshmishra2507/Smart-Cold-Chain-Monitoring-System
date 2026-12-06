"""Management commands.

    python -m app.cli bootstrap        # roles/permissions, organisation, initial admin (idempotent)
    python -m app.cli seed-sample      # illustrative sites/areas/profiles/simulated devices (idempotent)
    python -m app.cli verify-audit     # verify the audit hash chain
    python -m app.cli worker-health    # exit 0 if the ingestion worker heartbeat is fresh (healthcheck)
    python -m app.cli reset-password --username NAME --reason TEXT   # new password read from stdin

``reset-password`` is the recovery path when no administrator can sign in. The password is read
from standard input (never from the command line, so it does not end up in shell history or the
process list); the user must change it at the next sign-in, the account is unlocked, all sessions
are revoked, and the reset is recorded in the audit trail as performed by ``cli``.
"""

from __future__ import annotations

import argparse
import sys

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import session_scope


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("bootstrap", help="create roles, permissions, organisation and initial admin")
    sub.add_parser("seed-sample", help="create illustrative sample infrastructure (no readings)")
    sub.add_parser("verify-audit", help="verify the audit trail hash chain")
    sub.add_parser("worker-health", help="exit 0 if the ingestion worker heartbeat is recent and MQTT is connected")
    reset = sub.add_parser("reset-password", help="set a temporary password for a user (read from stdin)")
    reset.add_argument("--username", required=True)
    reset.add_argument("--reason", required=True, help="recorded in the audit trail")
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level, "text")

    if args.command == "bootstrap":
        from app.services import bootstrap

        with session_scope() as db:
            bootstrap.run(db, settings)
            if settings.seed_sample_data:
                from app.services import sample_data

                sample_data.seed(db)
        print("bootstrap complete")
    elif args.command == "seed-sample":
        from app.services import sample_data

        with session_scope() as db:
            sample_data.seed(db)
        print("sample data ensured")
    elif args.command == "verify-audit":
        from app.services.audit import verify_chain

        with session_scope() as db:
            result = verify_chain(db)
        print(f"audit chain valid={result.valid} checked={result.checked} "
              f"first_invalid_id={result.first_invalid_id} problem={result.problem}")
        return 0 if result.valid else 2
    elif args.command == "worker-health":
        return _worker_health()
    elif args.command == "reset-password":
        return _reset_password(args.username, args.reason)
    return 0


def _reset_password(username: str, reason: str) -> int:
    from sqlalchemy import select

    from app.core.errors import DomainError
    from app.models.user import User
    from app.services import users
    from app.services.audit import Actor

    if len(reason.strip()) < 3:
        print("error: a reason of at least 3 characters is required", file=sys.stderr)
        return 2
    password = sys.stdin.readline().rstrip("\r\n")
    if not password:
        print("error: provide the temporary password on standard input", file=sys.stderr)
        return 2
    with session_scope() as db:
        user = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
        if user is None:
            print(f"error: no user named {username!r}", file=sys.stderr)
            return 1
        try:
            users.reset_password(db, Actor.system("cli"), user.id, password, reason.strip())
        except DomainError as exc:
            print(f"error: {exc.message}", file=sys.stderr)
            return 1
        inactive = not user.is_active
    print(f"password reset for {username}; it must be changed at the next sign-in")
    if inactive:
        print("note: this account is deactivated; another administrator must activate it")
    return 0


def _worker_health() -> int:
    """Container healthcheck for the worker: a recent heartbeat row written while MQTT was connected."""
    from sqlalchemy import select

    from app.api.system import WORKER_STALE_AFTER
    from app.core.timeutil import utcnow
    from app.models.settings import ServiceHeartbeat

    with session_scope() as db:
        hb = db.execute(select(ServiceHeartbeat).where(ServiceHeartbeat.name == "worker")).scalar_one_or_none()
        if hb is None or utcnow() - hb.last_seen_at > WORKER_STALE_AFTER:
            print("worker heartbeat missing or stale")
            return 1
        if not (hb.details or {}).get("mqtt_connected", False):
            print("worker running but not connected to MQTT")
            return 1
    print("worker healthy")
    return 0


if __name__ == "__main__":
    sys.exit(main())
