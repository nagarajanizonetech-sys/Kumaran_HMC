"""add exam catalog nodes, investigation catalog/rules, and structured visit findings/orders

Revision ID: 8e5f2b47d0a3
Revises: 7d4e1a36c9f2
Create Date: 2026-12-12
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "8e5f2b47d0a3"
down_revision = "7d4e1a36c9f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exam_catalog_nodes",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("parent_id", sa.String(length=64), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("applies_to", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("red_flag", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("content_status", sa.String(length=24), nullable=False, server_default=sa.text("'draft'")),
        sa.Column("reviewed_by", sa.String(length=64), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "kind IN ('region', 'side', 'location', 'problem_type', 'detail', 'complaint_chip')",
            name="ck_exam_catalog_nodes_kind",
        ),
        sa.CheckConstraint(
            "content_status IN ('draft', 'reviewed')",
            name="ck_exam_catalog_nodes_content_status",
        ),
        sa.ForeignKeyConstraint(["parent_id"], ["exam_catalog_nodes.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_exam_catalog_nodes_parent", "exam_catalog_nodes", ["parent_id"])
    op.create_index("ix_exam_catalog_nodes_kind_active", "exam_catalog_nodes", ["kind", "is_active"])
    op.execute(
        """
        CREATE UNIQUE INDEX uq_exam_catalog_nodes_active_slug
        ON exam_catalog_nodes (kind, COALESCE(parent_id, ''), lower(code))
        WHERE deleted_at IS NULL
        """
    )

    op.create_table(
        "investigation_catalog",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("modality", sa.String(length=32), nullable=False),
        sa.Column("default_view", sa.String(length=200), nullable=False, server_default=sa.text("''")),
        sa.Column("body_part_code", sa.String(length=100), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "modality IN ('X-ray', 'MRI', 'CT', 'Ultrasound', 'DEXA', 'NCV/EMG', 'Blood test', 'Other')",
            name="ck_investigation_catalog_modality",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_investigation_catalog_modality_active",
        "investigation_catalog",
        ["modality", "is_active"],
    )

    op.create_table(
        "investigation_rules",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("condition", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("investigation_id", sa.String(length=64), nullable=False),
        sa.Column("priority", sa.String(length=24), nullable=False, server_default=sa.text("'first_line'")),
        sa.Column("reason", sa.String(length=255), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("content_status", sa.String(length=24), nullable=False, server_default=sa.text("'draft'")),
        sa.Column("reviewed_by", sa.String(length=64), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "priority IN ('first_line', 'if_needed', 'specialist')",
            name="ck_investigation_rules_priority",
        ),
        sa.CheckConstraint(
            "content_status IN ('draft', 'reviewed')",
            name="ck_investigation_rules_content_status",
        ),
        sa.ForeignKeyConstraint(["investigation_id"], ["investigation_catalog.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_investigation_rules_active_sort",
        "investigation_rules",
        ["is_active", "sort_order"],
    )

    op.add_column(
        "visits",
        sa.Column(
            "examination_findings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "visits",
        sa.Column(
            "investigation_orders",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("visits", "investigation_orders")
    op.drop_column("visits", "examination_findings")
    op.drop_index("ix_investigation_rules_active_sort", table_name="investigation_rules")
    op.drop_table("investigation_rules")
    op.drop_index("ix_investigation_catalog_modality_active", table_name="investigation_catalog")
    op.drop_table("investigation_catalog")
    op.execute("DROP INDEX IF EXISTS uq_exam_catalog_nodes_active_slug")
    op.drop_index("ix_exam_catalog_nodes_kind_active", table_name="exam_catalog_nodes")
    op.drop_index("ix_exam_catalog_nodes_parent", table_name="exam_catalog_nodes")
    op.drop_table("exam_catalog_nodes")
