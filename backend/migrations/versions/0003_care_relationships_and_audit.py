"""Care relationships, consent and audit (M2): connection_invitations, care_relationships,
consent_records, audit_logs, and the trigger that keeps audit_logs append-only.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copy of the four scopes at this revision (a migration must not import app code).
SCOPES = ("medical_records", "medications", "documents", "rehabilitation")


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    scope_list = ", ".join(f"'{s}'" for s in SCOPES)
    scope_array = f"ARRAY[{scope_list}]::varchar[]"

    op.create_table(
        "connection_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("initiator_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(8), nullable=False),
        sa.Column("proposed_scopes", postgresql.ARRAY(sa.String(20)), nullable=True),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("accepted_by_id", sa.Uuid(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_connection_invitations")),
        sa.UniqueConstraint("code", name=op.f("uq_connection_invitations_code")),
        sa.ForeignKeyConstraint(
            ["initiator_id"],
            ["users.id"],
            name=op.f("fk_connection_invitations_initiator_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["accepted_by_id"],
            ["users.id"],
            name=op.f("fk_connection_invitations_accepted_by_id_users"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'expired', 'cancelled')",
            name=op.f("ck_connection_invitations_status"),
        ),
        sa.CheckConstraint(
            f"proposed_scopes IS NULL OR proposed_scopes <@ {scope_array}",
            name=op.f("ck_connection_invitations_proposed_scopes_known"),
        ),
        sa.CheckConstraint(
            "(status = 'accepted') = (accepted_by_id IS NOT NULL)",
            name=op.f("ck_connection_invitations_accepted_by_matches_status"),
        ),
        sa.CheckConstraint(
            "code ~ '^[A-Z2-9]{8}$'", name=op.f("ck_connection_invitations_code_format")
        ),
    )
    op.create_index(
        "ix_connection_invitations_initiator_id_status",
        "connection_invitations",
        ["initiator_id", "status"],
    )

    op.create_table(
        "care_relationships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        _timestamp("created_at"),
        sa.Column("terminated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("terminated_by_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_care_relationships")),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["users.id"], name=op.f("fk_care_relationships_patient_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"], ["users.id"], name=op.f("fk_care_relationships_doctor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["terminated_by_id"],
            ["users.id"],
            name=op.f("fk_care_relationships_terminated_by_id_users"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'terminated')", name=op.f("ck_care_relationships_status")
        ),
        sa.CheckConstraint(
            "patient_id <> doctor_id", name=op.f("ck_care_relationships_different_users")
        ),
        sa.CheckConstraint(
            "(status = 'terminated') = (terminated_at IS NOT NULL)"
            " AND (status = 'terminated') = (terminated_by_id IS NOT NULL)",
            name=op.f("ck_care_relationships_termination_matches_status"),
        ),
    )
    op.create_index(
        "uq_care_relationships_active_pair",
        "care_relationships",
        ["patient_id", "doctor_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "ix_care_relationships_doctor_id_status", "care_relationships", ["doctor_id", "status"]
    )

    op.create_table(
        "consent_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("relationship_id", sa.Uuid(), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        _timestamp("granted_at"),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consent_records")),
        sa.ForeignKeyConstraint(
            ["relationship_id"],
            ["care_relationships.id"],
            name=op.f("fk_consent_records_relationship_id_care_relationships"),
        ),
        sa.CheckConstraint(f"scope IN ({scope_list})", name=op.f("ck_consent_records_scope")),
        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= granted_at",
            name=op.f("ck_consent_records_revoked_after"),
        ),
    )
    op.create_index(
        "uq_consent_records_active_scope",
        "consent_records",
        ["relationship_id", "scope"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("resource_type", sa.String(40), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column("outcome", sa.String(10), nullable=False),
        sa.Column("metadata", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
        sa.CheckConstraint(
            "outcome IN ('success', 'denied', 'error')", name=op.f("ck_audit_logs_outcome")
        ),
    )
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])
    op.create_index("ix_audit_logs_actor_id_created_at", "audit_logs", ["actor_id", "created_at"])

    # Append-only: any UPDATE or DELETE on an audit row raises an error (NFR-004).
    # TRUNCATE is a different statement and is not blocked; only the dev-only reset
    # command (app.dev_reset) uses it, with its own safety checks.
    op.execute(
        """
        CREATE FUNCTION audit_logs_reject_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only: % is not allowed', TG_OP;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_logs_append_only
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_reject_change()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_logs_append_only ON audit_logs")
    op.execute("DROP FUNCTION audit_logs_reject_change()")
    op.drop_index("ix_audit_logs_actor_id_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("uq_consent_records_active_scope", table_name="consent_records")
    op.drop_table("consent_records")
    op.drop_index("ix_care_relationships_doctor_id_status", table_name="care_relationships")
    op.drop_index("uq_care_relationships_active_pair", table_name="care_relationships")
    op.drop_table("care_relationships")
    op.drop_index(
        "ix_connection_invitations_initiator_id_status", table_name="connection_invitations"
    )
    op.drop_table("connection_invitations")
