"""Referrals and rehabilitation (M6): referrals, referral_document_shares, rehab_plans,
exercises, exercise_versions, exercise_adherence_logs, progress_reports,
progress_report_versions, report_comments; schedule_versions accepts 'exercise'.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REFERRAL_STATUSES = (
    "'awaiting_patient_consent', 'pending', 'accepted', 'rejected', 'cancelled', 'completed'"
)
CANCEL_REASONS = (
    "'doctor_cancelled', 'patient_declined', 'patient_ended', 'consent_revoked', "
    "'relationship_ended', 'account_deactivated'"
)
APPEND_ONLY = ("progress_report_versions", "report_comments")


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _when(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _fk(table: str, column: str, target: str, **kwargs) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"), **kwargs
    )


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _set_schedule_source_types(values: str) -> None:
    # op.f(): the name is already final, so the naming convention must not prefix it again.
    name = op.f("ck_schedule_versions_source_type")
    op.drop_constraint(name, "schedule_versions", type_="check")
    op.create_check_constraint(name, "schedule_versions", f"source_type IN ({values})")


def upgrade() -> None:
    _set_schedule_source_types("'doctor_medication', 'personal_reminder', 'exercise'")

    table = "referrals"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("physiotherapist_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column("goals", sa.String(1000), nullable=True),
        sa.Column("precautions", sa.String(1000), nullable=True),
        sa.Column(
            "status", sa.String(30), server_default="awaiting_patient_consent", nullable=False
        ),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("cancel_reason", sa.String(30), nullable=True),
        _when("patient_consented_at"),
        _when("accepted_at"),
        _when("closed_at"),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "patient_id", "users"),
        _fk(table, "doctor_id", "users"),
        _fk(table, "physiotherapist_id", "users"),
        _check(table, "status", f"status IN ({REFERRAL_STATUSES})"),
        _check(
            table, "cancel_reason", f"cancel_reason IS NULL OR cancel_reason IN ({CANCEL_REASONS})"
        ),
        _check(table, "cancel_set", "(status = 'cancelled') = (cancel_reason IS NOT NULL)"),
        _check(table, "rejection_set", "(status = 'rejected') = (rejection_reason IS NOT NULL)"),
        _check(
            table,
            "three_people",
            "num_nonnulls(patient_id, doctor_id, physiotherapist_id) = 3"
            " AND patient_id <> doctor_id AND patient_id <> physiotherapist_id"
            " AND doctor_id <> physiotherapist_id",
        ),
    )
    op.create_index(
        "uq_referrals_one_open",
        table,
        ["patient_id", "physiotherapist_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('awaiting_patient_consent', 'pending', 'accepted')"),
    )
    op.create_index(f"ix_{table}_patient_id_status", table, ["patient_id", "status"])
    op.create_index(
        f"ix_{table}_physiotherapist_id_status", table, ["physiotherapist_id", "status"]
    )

    table = "referral_document_shares"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("referral_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(10), server_default="proposed", nullable=False),
        _timestamp("created_at"),
        _when("revoked_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "referral_id", "referrals"),
        _fk(table, "document_id", "medical_documents", ondelete="CASCADE"),
        sa.UniqueConstraint("referral_id", "document_id", name=f"uq_{table}_pair"),
        _check(table, "status", "status IN ('proposed', 'active', 'revoked')"),
        _check(table, "revoked_at_set", "(status = 'revoked') = (revoked_at IS NOT NULL)"),
    )

    table = "rehab_plans"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("referral_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("physiotherapist_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("goals", sa.String(1000), nullable=True),
        sa.Column("status", sa.String(10), server_default="active", nullable=False),
        _when("closed_at"),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "referral_id", "referrals"),
        _fk(table, "patient_id", "users"),
        _fk(table, "physiotherapist_id", "users"),
        sa.UniqueConstraint("referral_id", name=op.f(f"uq_{table}_referral_id")),
        _check(table, "status", "status IN ('active', 'completed', 'cancelled')"),
    )

    table = "exercises"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("sets", sa.Integer(), nullable=False),
        sa.Column("repetitions", sa.Integer(), nullable=False),
        sa.Column("hold_seconds", sa.Integer(), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("schedule", postgresql.JSONB(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        _when("ended_at"),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "plan_id", "rehab_plans"),
        _fk(table, "patient_id", "users"),
        _check(table, "sets_range", "sets BETWEEN 1 AND 20"),
        _check(table, "repetitions_range", "repetitions BETWEEN 1 AND 100"),
        _check(table, "hold_range", "hold_seconds IS NULL OR hold_seconds BETWEEN 1 AND 600"),
        _check(table, "version_positive", "version >= 1"),
    )
    op.create_index(f"ix_{table}_plan_id", table, ["plan_id"])

    table = "exercise_versions"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exercise_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("sets", sa.Integer(), nullable=False),
        sa.Column("repetitions", sa.Integer(), nullable=False),
        sa.Column("hold_seconds", sa.Integer(), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        _when("effective_to"),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "exercise_id", "exercises"),
        sa.UniqueConstraint("exercise_id", "version", name=f"uq_{table}_exercise_version"),
        _check(table, "version_positive", "version >= 1"),
        _check(table, "interval_order", "effective_to IS NULL OR effective_to >= effective_from"),
    )
    op.create_index(
        f"uq_{table}_one_open",
        table,
        ["exercise_id"],
        unique=True,
        postgresql_where=sa.text("effective_to IS NULL"),
    )

    table = "exercise_adherence_logs"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exercise_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("response", sa.String(10), nullable=False),
        sa.Column("pain_level", sa.Integer(), nullable=True),
        sa.Column("difficulty", sa.String(10), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("client_operation_id", sa.Uuid(), nullable=False),
        sa.Column("schedule_version", sa.Integer(), nullable=False),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "exercise_id", "exercises"),
        _fk(table, "patient_id", "users"),
        sa.UniqueConstraint("client_operation_id", name=op.f(f"uq_{table}_client_operation_id")),
        sa.UniqueConstraint("exercise_id", "scheduled_at", name=f"uq_{table}_occurrence"),
        _check(table, "response", "response IN ('completed', 'skipped')"),
        _check(table, "pain_range", "pain_level IS NULL OR pain_level BETWEEN 0 AND 10"),
        _check(table, "difficulty", "difficulty IS NULL OR difficulty IN ('easy', 'ok', 'hard')"),
        _check(
            table,
            "ratings_only_when_done",
            "response = 'completed' OR (pain_level IS NULL AND difficulty IS NULL)",
        ),
        _check(table, "schedule_version_positive", "schedule_version >= 1"),
    )
    op.create_index(f"ix_{table}_patient_id_scheduled_at", table, ["patient_id", "scheduled_at"])

    table = "progress_reports"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("physiotherapist_id", sa.Uuid(), nullable=False),
        sa.Column("report_type", sa.String(20), nullable=False),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "plan_id", "rehab_plans"),
        _fk(table, "physiotherapist_id", "users"),
        _check(table, "report_type", "report_type IN ('progress_note', 'final_report')"),
    )
    op.create_index(f"ix_{table}_plan_id", table, ["plan_id"])

    table = "progress_report_versions"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("summary", sa.String(4000), nullable=False),
        sa.Column("observations", sa.String(4000), nullable=True),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "report_id", "progress_reports"),
        sa.UniqueConstraint("report_id", "version", name=f"uq_{table}_version"),
        _check(table, "version_positive", "version >= 1"),
    )

    table = "report_comments"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.String(2000), nullable=False),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "report_id", "progress_reports"),
        _fk(table, "doctor_id", "users"),
    )
    op.create_index(f"ix_{table}_report_id", table, ["report_id"])

    # Append-only, like audit_logs: any UPDATE or DELETE raises an error (ADR-030).
    for table in APPEND_ONLY:
        op.execute(
            f"""
            CREATE FUNCTION {table}_reject_change() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION '{table} is append-only: % is not allowed', TG_OP;
            END;
            $$
            """
        )
        op.execute(
            f"""
            CREATE TRIGGER {table}_append_only
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION {table}_reject_change()
            """
        )


def downgrade() -> None:
    for table in APPEND_ONLY:
        op.execute(f"DROP TRIGGER {table}_append_only ON {table}")
        op.execute(f"DROP FUNCTION {table}_reject_change()")
    # Dropping a table also drops its indexes.
    for table in (
        "report_comments",
        "progress_report_versions",
        "progress_reports",
        "exercise_adherence_logs",
        "exercise_versions",
        "exercises",
        "rehab_plans",
        "referral_document_shares",
        "referrals",
    ):
        op.drop_table(table)
    op.execute("DELETE FROM schedule_versions WHERE source_type = 'exercise'")
    _set_schedule_source_types("'doctor_medication', 'personal_reminder'")
