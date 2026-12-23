"""link documents to investigation orders and backfill order ids

Revision ID: 9f6a3c58e1b4
Revises: 8e5f2b47d0a3
Create Date: 2026-12-15
"""

import json

from alembic import op
import sqlalchemy as sa

revision = "9f6a3c58e1b4"
down_revision = "8e5f2b47d0a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("investigation_order_id", sa.String(length=64), nullable=True))
    op.add_column("documents", sa.Column("requested_label", sa.String(length=255), nullable=True))
    op.create_index("ix_documents_investigation_order", "documents", ["investigation_order_id"])

    # Backfill stable ids for any existing investigation_orders missing an id
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "INSERT INTO counters (name, value) VALUES ('investigation_order', 1000) "
            "ON CONFLICT (name) DO NOTHING"
        )
    )
    rows = conn.execute(
        sa.text("SELECT id, investigation_orders FROM visits WHERE jsonb_array_length(investigation_orders) > 0")
    ).fetchall()
    backfilled = 0
    for visit_id, orders in rows:
        if not isinstance(orders, list):
            continue
        changed = False
        new_orders = []
        for order in orders:
            if isinstance(order, dict) and not str(order.get("id") or "").strip():
                next_val = conn.execute(
                    sa.text(
                        "UPDATE counters SET value = value + 1 WHERE name = 'investigation_order' RETURNING value"
                    )
                ).scalar_one()
                updated_order = {**order, "id": f"IVO-{next_val}"}
                new_orders.append(updated_order)
                changed = True
                backfilled += 1
            else:
                new_orders.append(order)
        if changed:
            conn.execute(
                sa.text("UPDATE visits SET investigation_orders = CAST(:orders AS jsonb) WHERE id = :vid"),
                {"orders": json.dumps(new_orders), "vid": visit_id},
            )
    print(f"Backfilled {backfilled} investigation order IDs.")


def downgrade() -> None:
    op.drop_index("ix_documents_investigation_order", table_name="documents")
    op.drop_column("documents", "requested_label")
    op.drop_column("documents", "investigation_order_id")
