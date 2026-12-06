"""Append-only protection for measurements and audit events; optional TimescaleDB hypertable.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05
"""

from __future__ import annotations

import logging
import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

APPEND_ONLY_TABLES = ("sensor_readings", "audit_events")


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION coldchain_forbid_modification() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'table % is append-only: % is not permitted', TG_TABLE_NAME, TG_OP
                USING ERRCODE = 'insufficient_privilege';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table in APPEND_ONLY_TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION coldchain_forbid_modification();"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            f"FOR EACH STATEMENT EXECUTE FUNCTION coldchain_forbid_modification();"
        )

    if os.environ.get("TIMESCALEDB_ENABLED", "false").lower() in {"1", "true", "yes"}:
        conn = op.get_bind()
        available = conn.execute(
            sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'timescaledb'")
        ).scalar()
        if available:
            op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
            op.execute(
                "SELECT create_hypertable('sensor_readings', 'recorded_at', "
                "chunk_time_interval => INTERVAL '7 days', migrate_data => TRUE, if_not_exists => TRUE)"
            )
            log.info("sensor_readings converted to a TimescaleDB hypertable")
        else:
            log.warning("TIMESCALEDB_ENABLED=true but the extension is not available; using plain PostgreSQL")


def downgrade() -> None:
    for table in APPEND_ONLY_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_truncate ON {table}")
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS coldchain_forbid_modification()")
