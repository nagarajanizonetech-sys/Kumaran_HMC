"""Remove Skin / Dermatology department and role.

Revision ID: 4a1e8f02c9b1
Revises: 239f1ddb95d3
Create Date: 2026-12-03 16:22:00.000000
"""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4a1e8f02c9b1"
down_revision: str | Sequence[str] | None = "239f1ddb95d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()

    checks = {
        "users": "SELECT COUNT(*) FROM users WHERE role = 'skin' OR department = 'skin'",
        "patients": "SELECT COUNT(*) FROM patients WHERE departments @> '[\"skin\"]'::jsonb",
        "appointments": "SELECT COUNT(*) FROM appointments WHERE department = 'skin'",
        "queue_entries": "SELECT COUNT(*) FROM queue_entries WHERE department = 'skin'",
        "visits": "SELECT COUNT(*) FROM visits WHERE department = 'skin'",
        "invoices": "SELECT COUNT(*) FROM invoices WHERE department = 'skin'",
        "follow_ups": "SELECT COUNT(*) FROM follow_ups WHERE department = 'skin'",
        "documents": "SELECT COUNT(*) FROM documents WHERE department = 'skin'",
        "charge_catalog": "SELECT COUNT(*) FROM charge_catalog WHERE department = 'skin'",
    }

    non_zero: dict[str, int] = {}
    for table, sql in checks.items():
        cnt = int(conn.execute(sa.text(sql)).scalar() or 0)
        if cnt > 0:
            non_zero[table] = cnt

    allow_delete = os.environ.get("ALLOW_SKIN_DATA_DELETE", "").strip().lower() == "true"
    if non_zero and not allow_delete:
        summary = ", ".join(f"{t}={c}" for t, c in non_zero.items())
        raise RuntimeError(
            f"Aborting skin-department removal migration: existing 'skin' data found ({summary}). "
            "Set ALLOW_SKIN_DATA_DELETE=true to purge/deactivate these rows and continue."
        )

    if non_zero:
        # Delete child rows for skin invoices and visits first (FK-safe order)
        conn.execute(
            sa.text("DELETE FROM refunds WHERE invoice_id IN (SELECT id FROM invoices WHERE department = 'skin')")
        )
        conn.execute(
            sa.text("DELETE FROM payments WHERE invoice_id IN (SELECT id FROM invoices WHERE department = 'skin')")
        )
        conn.execute(
            sa.text("DELETE FROM invoice_charges WHERE invoice_id IN (SELECT id FROM invoices WHERE department = 'skin')")
        )
        conn.execute(sa.text("DELETE FROM invoices WHERE department = 'skin'"))
        conn.execute(sa.text("DELETE FROM queue_entries WHERE department = 'skin'"))
        conn.execute(
            sa.text("DELETE FROM visit_procedures WHERE visit_id IN (SELECT id FROM visits WHERE department = 'skin')")
        )
        conn.execute(
            sa.text("DELETE FROM prescription_images WHERE visit_id IN (SELECT id FROM visits WHERE department = 'skin')")
        )
        conn.execute(
            sa.text("DELETE FROM prescription_items WHERE visit_id IN (SELECT id FROM visits WHERE department = 'skin')")
        )
        conn.execute(sa.text("DELETE FROM documents WHERE department = 'skin'"))
        conn.execute(sa.text("DELETE FROM visits WHERE department = 'skin'"))
        conn.execute(sa.text("DELETE FROM appointments WHERE department = 'skin'"))
        conn.execute(sa.text("DELETE FROM follow_ups WHERE department = 'skin'"))
        conn.execute(sa.text("DELETE FROM charge_catalog WHERE department = 'skin'"))

        # Strip 'skin' from patients.departments JSONB array
        conn.execute(
            sa.text(
                "UPDATE patients SET departments = "
                "CASE WHEN jsonb_array_length(departments - 'skin') = 0 "
                "THEN '[\"orthopaedics\"]'::jsonb ELSE (departments - 'skin') END "
                "WHERE departments @> '[\"skin\"]'::jsonb"
            )
        )

        # Deactivate skin users with audit_logs, delete others
        conn.execute(
            sa.text(
                "UPDATE users SET is_active = false, role = 'orthopaedics', department = 'orthopaedics' "
                "WHERE (role = 'skin' OR department = 'skin') "
                "AND id IN (SELECT DISTINCT user_id FROM audit_logs WHERE user_id IS NOT NULL)"
            )
        )
        conn.execute(
            sa.text("DELETE FROM refresh_tokens WHERE user_id IN (SELECT id FROM users WHERE role = 'skin' OR department = 'skin')")
        )
        conn.execute(sa.text("DELETE FROM users WHERE role = 'skin' OR department = 'skin'"))

    # Always remove skin fee_settings and department row
    conn.execute(sa.text("DELETE FROM fee_settings WHERE department = 'skin'"))
    conn.execute(sa.text("DELETE FROM departments WHERE id = 'skin'"))

    # Update ck_users_role CHECK constraint to remove 'skin'
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.create_check_constraint(
        "ck_users_role",
        "users",
        "role IN ('reception', 'orthopaedics', 'admin')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.create_check_constraint(
        "ck_users_role",
        "users",
        "role IN ('reception', 'orthopaedics', 'skin', 'admin')",
    )

    conn = op.get_bind()
    conn.execute(
        sa.text(
            "INSERT INTO departments (id, name, is_active) VALUES ('skin', 'Skin & Dermatology', false) "
            "ON CONFLICT (id) DO NOTHING"
        )
    )
    conn.execute(
        sa.text(
            "INSERT INTO fee_settings (department, amount, currency) VALUES ('skin', 700.00, 'INR') "
            "ON CONFLICT (department) DO NOTHING"
        )
    )
