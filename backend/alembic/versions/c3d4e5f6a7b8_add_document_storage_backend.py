"""add storage_backend, storage_meta, and purged_at to documents

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("storage_backend", sa.String(length=32), nullable=False, server_default=sa.text("'local'")),
    )
    op.add_column(
        "documents",
        sa.Column("storage_meta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("purged_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_documents_storage_backend", "documents", ["storage_backend"])


def downgrade() -> None:
    op.drop_index("ix_documents_storage_backend", table_name="documents")
    op.drop_column("documents", "purged_at")
    op.drop_column("documents", "storage_meta")
    op.drop_column("documents", "storage_backend")
