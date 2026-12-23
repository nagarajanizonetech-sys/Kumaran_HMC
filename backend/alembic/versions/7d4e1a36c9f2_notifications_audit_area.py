"""notifications state, audit patient_id/summary/immutability, and patient area

Revision ID: 7d4e1a36c9f2
Revises: 6c3d0f25b8e1
Create Date: 2026-12-05
"""

from alembic import op
import sqlalchemy as sa

revision = "7d4e1a36c9f2"
down_revision = "6c3d0f25b8e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. notification_states
    op.create_table(
        "notification_states",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("notification_key", sa.String(length=160), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "notification_key", name="uq_notification_states_user_key"),
    )
    op.create_index("ix_notification_states_user_updated", "notification_states", ["user_id", "updated_at"])

    # 2. patients.area + lower(area) index
    op.add_column("patients", sa.Column("area", sa.String(length=80), nullable=True))
    op.execute("CREATE INDEX ix_patients_area_lower ON patients (lower(area))")

    # 3. audit_logs.patient_id + audit_logs.summary + index
    op.add_column("audit_logs", sa.Column("patient_id", sa.String(length=64), nullable=True))
    op.add_column("audit_logs", sa.Column("summary", sa.String(length=255), nullable=True))
    op.create_index("ix_audit_logs_patient_created", "audit_logs", ["patient_id", "created_at"])

    # 4. Safe backfill of audit_logs.patient_id
    op.execute(
        """
        UPDATE audit_logs SET patient_id = entity_id
        WHERE patient_id IS NULL AND entity_type = 'patient' AND entity_id IS NOT NULL
        """
    )
    op.execute(
        """
        UPDATE audit_logs SET patient_id = COALESCE(after_data->>'patientId', before_data->>'patientId')
        WHERE patient_id IS NULL AND (after_data ? 'patientId' OR before_data ? 'patientId')
        """
    )
    op.execute(
        """
        UPDATE audit_logs a SET patient_id = v.patient_id
        FROM visits v
        WHERE a.patient_id IS NULL AND a.entity_type IN ('visit', 'consultation', 'vitals') AND a.entity_id = v.id
        """
    )
    op.execute(
        """
        UPDATE audit_logs a SET patient_id = q.patient_id
        FROM queue_entries q
        WHERE a.patient_id IS NULL AND a.entity_type = 'queue' AND a.entity_id = q.id
        """
    )
    op.execute(
        """
        UPDATE audit_logs a SET patient_id = i.patient_id
        FROM invoices i
        WHERE a.patient_id IS NULL AND a.entity_type IN ('invoice', 'payment', 'refund', 'charge', 'invoice_charge') AND a.entity_id = i.id
        """
    )
    op.execute(
        """
        UPDATE audit_logs a SET patient_id = d.patient_id
        FROM documents d
        WHERE a.patient_id IS NULL AND a.entity_type = 'document' AND a.entity_id = d.id
        """
    )
    op.execute(
        """
        UPDATE audit_logs a SET patient_id = f.patient_id
        FROM follow_ups f
        WHERE a.patient_id IS NULL AND a.entity_type = 'follow_up' AND a.entity_id = f.id
        """
    )

    # 5. Append-only trigger on audit_logs (blocks UPDATE & DELETE; TRUNCATE still works)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_audit_logs_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only: % is not allowed', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_logs_immutable
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW
        EXECUTE FUNCTION prevent_audit_logs_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS prevent_audit_logs_mutation()")
    op.drop_index("ix_audit_logs_patient_created", table_name="audit_logs")
    op.drop_column("audit_logs", "summary")
    op.drop_column("audit_logs", "patient_id")
    op.execute("DROP INDEX IF EXISTS ix_patients_area_lower")
    op.drop_column("patients", "area")
    op.drop_index("ix_notification_states_user_updated", table_name="notification_states")
    op.drop_table("notification_states")
