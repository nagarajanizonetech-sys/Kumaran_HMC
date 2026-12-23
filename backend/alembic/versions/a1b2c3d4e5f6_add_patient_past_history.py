"""add patient_past_history, revisions, catalog, and visit snapshot/review fields

Revision ID: a1b2c3d4e5f6
Revises: 9f6a3c58e1b4
Create Date: 2026-12-16
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "a1b2c3d4e5f6"
down_revision = "9f6a3c58e1b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "patient_past_history",
        sa.Column("patient_id", sa.String(length=32), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        sa.Column("updated_by_name", sa.String(length=120), nullable=True),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("patient_id"),
    )

    op.create_table(
        "patient_past_history_revisions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("patient_id", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("changed_sections", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("changed_by", sa.String(length=64), nullable=True),
        sa.Column("changed_by_name", sa.String(length=120), nullable=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_patient_past_history_revisions_patient",
        "patient_past_history_revisions",
        ["patient_id", "version"],
    )

    op.create_table(
        "past_history_catalog",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("section", sa.String(length=32), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("content_status", sa.String(length=24), nullable=False, server_default=sa.text("'draft'")),
        sa.Column("reviewed_by", sa.String(length=64), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "section IN ('medical', 'surgical', 'injury', 'drug_group', 'allergy', 'family', 'personal', 'menstrual')",
            name="ck_past_history_catalog_section",
        ),
        sa.CheckConstraint(
            "content_status IN ('draft', 'reviewed')",
            name="ck_past_history_catalog_content_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_past_history_catalog_section_active",
        "past_history_catalog",
        ["section", "is_active"],
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_past_history_catalog_active_code
        ON past_history_catalog (section, lower(code))
        WHERE deleted_at IS NULL
        """
    )

    op.add_column("visits", sa.Column("past_history_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("visits", sa.Column("past_history_reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("visits", sa.Column("past_history_reviewed_by", sa.String(length=120), nullable=True))


def downgrade() -> None:
    op.drop_column("visits", "past_history_reviewed_by")
    op.drop_column("visits", "past_history_reviewed_at")
    op.drop_column("visits", "past_history_snapshot")
    op.execute("DROP INDEX IF EXISTS uq_past_history_catalog_active_code")
    op.drop_index("ix_past_history_catalog_section_active", table_name="past_history_catalog")
    op.drop_table("past_history_catalog")
    op.drop_index("ix_patient_past_history_revisions_patient", table_name="patient_past_history_revisions")
    op.drop_table("patient_past_history_revisions")
    op.drop_table("patient_past_history")
