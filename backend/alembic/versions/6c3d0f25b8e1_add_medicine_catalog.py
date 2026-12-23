"""Add medicine_catalog table and seed default orthopaedic medicines.

Revision ID: 6c3d0f25b8e1
Revises: 5b2c9e14a7d0
Create Date: 2026-12-04 13:16:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.services.default_medicines import get_default_medicines

revision: str = "6c3d0f25b8e1"
down_revision: str | Sequence[str] | None = "5b2c9e14a7d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "medicine_catalog",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("strength", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("form", sa.String(length=32), nullable=False, server_default="Tablet"),
        sa.Column("default_dosage", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("default_route", sa.String(length=64), nullable=False, server_default="Oral"),
        sa.Column("default_frequency", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("default_duration", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("default_instructions", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "form IN ('Tablet', 'Capsule', 'Syrup', 'Injection', 'Ointment/Gel', 'Drops', 'Other')",
            name="ck_medicine_catalog_form",
        ),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_medicine_catalog_name_strength_active "
        "ON medicine_catalog (lower(name), lower(strength)) WHERE deleted_at IS NULL"
    )

    conn = op.get_bind()
    defaults = get_default_medicines()
    for idx, med in enumerate(defaults, start=101):
        med_id = f"MED-{idx}"
        conn.execute(
            sa.text(
                "INSERT INTO medicine_catalog "
                "(id, name, strength, form, default_dosage, default_route, default_frequency, default_duration, default_instructions, is_active) "
                "VALUES (:id, :name, :strength, :form, :dosage, :route, :freq, :dur, :inst, true) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {
                "id": med_id,
                "name": med["name"],
                "strength": med["strength"],
                "form": med["form"],
                "dosage": med["default_dosage"],
                "route": med["default_route"],
                "freq": med["default_frequency"],
                "dur": med["default_duration"],
                "inst": med["default_instructions"],
            },
        )
    max_counter = 100 + len(defaults)
    conn.execute(
        sa.text(
            "INSERT INTO counters (name, value) VALUES ('medicine', :val) "
            "ON CONFLICT (name) DO UPDATE SET value = GREATEST(counters.value, EXCLUDED.value)"
        ),
        {"val": max_counter},
    )


def downgrade() -> None:
    op.drop_index("uq_medicine_catalog_name_strength_active", table_name="medicine_catalog")
    op.drop_table("medicine_catalog")
