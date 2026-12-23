"""Add soft delete columns to follow_ups.

Revision ID: 5b2c9e14a7d0
Revises: 4a1e8f02c9b1
Create Date: 2026-12-04 12:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5b2c9e14a7d0"
down_revision: str | Sequence[str] | None = "4a1e8f02c9b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("follow_ups", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("follow_ups", sa.Column("deleted_by", sa.String(length=64), nullable=True))
    op.create_index("ix_follow_ups_deleted_at", "follow_ups", ["deleted_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_follow_ups_deleted_at", table_name="follow_ups")
    op.drop_column("follow_ups", "deleted_by")
    op.drop_column("follow_ups", "deleted_at")
