"""service heartbeats

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05 07:07:43.147063
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('service_heartbeats',
    sa.Column('name', sa.String(length=60), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.PrimaryKeyConstraint('name', name=op.f('pk_service_heartbeats'))
    )


def downgrade() -> None:
    op.drop_table('service_heartbeats')
