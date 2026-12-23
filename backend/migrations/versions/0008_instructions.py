"""Doctor instructions (M7 PR 1): instructions and instruction_versions; approved
versions are immutable (a trigger refuses UPDATE and DELETE of an approved row).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}")
    )


def upgrade() -> None:
    table = "instructions"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("recipient_role", sa.String(20), nullable=False),
        sa.Column("referral_id", sa.Uuid(), nullable=True),
        sa.Column("origin", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("current_version_id", sa.Uuid(), nullable=True),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.CheckConstraint(
            "recipient_role IN ('patient', 'physiotherapist')",
            name=op.f("ck_instructions_recipient_role"),
        ),
        sa.CheckConstraint(
            "origin IN ('plain_text', 'voice_ai')", name=op.f("ck_instructions_origin")
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'approved', 'rejected')", name=op.f("ck_instructions_status")
        ),
        sa.CheckConstraint(
            "(recipient_role = 'physiotherapist') = (referral_id IS NOT NULL)",
            name=op.f("ck_instructions_referral_iff_physiotherapist"),
        ),
        sa.CheckConstraint(
            "status <> 'approved' OR current_version_id IS NOT NULL",
            name=op.f("ck_instructions_approved_has_current_version"),
        ),
        _fk(table, "patient_id", "users"),
        _fk(table, "doctor_id", "users"),
        _fk(table, "referral_id", "referrals"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_instructions")),
    )
    op.create_index("ix_instructions_patient_id", table, ["patient_id"])
    op.create_index("ix_instructions_referral_id", table, ["referral_id"])

    table = "instruction_versions"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("instruction_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("is_approved", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        _timestamp("created_at"),
        sa.CheckConstraint(
            "version_number >= 1", name=op.f("ck_instruction_versions_version_positive")
        ),
        sa.CheckConstraint(
            "is_approved = (approved_at IS NOT NULL)",
            name=op.f("ck_instruction_versions_approved_at_iff_approved"),
        ),
        _fk(table, "instruction_id", "instructions"),
        _fk(table, "created_by_id", "users"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_instruction_versions")),
        sa.UniqueConstraint(
            "instruction_id", "version_number", name="uq_instruction_versions_number"
        ),
    )
    op.create_foreign_key(
        op.f("fk_instructions_current_version_id_instruction_versions"),
        "instructions",
        "instruction_versions",
        ["current_version_id"],
        ["id"],
    )

    # FR-062: an approved version is never changed or deleted. A draft (voice, PR 3) may
    # be edited and then approved, which is an UPDATE of an unapproved row.
    op.execute(
        """
        CREATE FUNCTION instruction_versions_keep_approved() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.is_approved THEN
                RAISE EXCEPTION 'approved instruction versions are immutable: % refused', TG_OP;
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER instruction_versions_immutable
        BEFORE UPDATE OR DELETE ON instruction_versions
        FOR EACH ROW EXECUTE FUNCTION instruction_versions_keep_approved()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER instruction_versions_immutable ON instruction_versions")
    op.execute("DROP FUNCTION instruction_versions_keep_approved()")
    op.drop_constraint(
        op.f("fk_instructions_current_version_id_instruction_versions"),
        "instructions",
        type_="foreignkey",
    )
    op.drop_table("instruction_versions")
    op.drop_table("instructions")
