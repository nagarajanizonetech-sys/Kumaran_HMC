"""add clinic_settings for bmi_scheme and backfill vitals bmi

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-22
"""

import json

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.services.bmi import calculate_bmi

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "clinic_settings",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("key"),
    )

    conn = op.get_bind()
    conn.execute(
        sa.text(
            "INSERT INTO clinic_settings (key, value) VALUES (:k, CAST(:v AS jsonb)) "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"k": "bmi_scheme", "v": json.dumps({"scheme": "asia_pacific"})},
    )

    # Backfill bmi inside visits.vitals JSONB without changing any other vitals fields
    visits_updated = 0
    visit_rows = conn.execute(sa.text("SELECT id, vitals FROM visits WHERE vitals IS NOT NULL")).fetchall()
    for row in visit_rows:
        vitals = dict(row[1]) if isinstance(row[1], dict) else None
        if not vitals:
            continue
        computed = calculate_bmi(vitals.get("height"), vitals.get("weight"))
        if vitals.get("bmi") != computed:
            vitals["bmi"] = computed
            conn.execute(
                sa.text("UPDATE visits SET vitals = CAST(:v AS jsonb) WHERE id = :id"),
                {"v": json.dumps(vitals), "id": row[0]},
            )
            visits_updated += 1

    # Backfill bmi inside queue_entries.vitals JSONB without changing any other vitals fields
    queue_updated = 0
    queue_rows = conn.execute(sa.text("SELECT id, vitals FROM queue_entries WHERE vitals IS NOT NULL")).fetchall()
    for row in queue_rows:
        vitals = dict(row[1]) if isinstance(row[1], dict) else None
        if not vitals:
            continue
        computed = calculate_bmi(vitals.get("height"), vitals.get("weight"))
        if vitals.get("bmi") != computed:
            vitals["bmi"] = computed
            conn.execute(
                sa.text("UPDATE queue_entries SET vitals = CAST(:v AS jsonb) WHERE id = :id"),
                {"v": json.dumps(vitals), "id": row[0]},
            )
            queue_updated += 1

    print(f"BMI backfill complete: visits updated={visits_updated}, queue_entries updated={queue_updated}")


def downgrade() -> None:
    op.drop_table("clinic_settings")
