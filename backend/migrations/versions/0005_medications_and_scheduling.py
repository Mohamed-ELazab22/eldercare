"""Medications and scheduling (M4): doctor_medications, personal_reminders,
schedule_versions, medication_adherence_logs.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}")
    )


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def upgrade() -> None:
    table = "doctor_medications"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("entered_name", sa.String(200), nullable=False),
        sa.Column("mapping_status", sa.String(10), server_default="unmapped", nullable=False),
        sa.Column("dosage", sa.String(200), nullable=False),
        sa.Column("instructions", sa.String(1000), nullable=True),
        sa.Column("schedule", postgresql.JSONB(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(10), server_default="active", nullable=False),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_reason", sa.String(200), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "patient_id", "users"),
        _fk(table, "doctor_id", "users"),
        _check(table, "status", "status IN ('active', 'stopped')"),
        _check(table, "mapping_status", "mapping_status IN ('mapped', 'unmapped')"),
        _check(table, "different_users", "patient_id <> doctor_id"),
        _check(table, "date_order", "end_date IS NULL OR end_date >= start_date"),
        _check(table, "stopped_at_set", "(status = 'stopped') = (stopped_at IS NOT NULL)"),
        _check(table, "version_positive", "version >= 1"),
    )
    op.create_index(f"ix_{table}_patient_id_status", table, ["patient_id", "status"])

    table = "personal_reminders"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("medication_name", sa.String(200), nullable=False),
        sa.Column("dosage_note", sa.String(200), nullable=True),
        sa.Column("schedule", postgresql.JSONB(), nullable=False),
        sa.Column("shared_with_doctors", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "patient_id", "users"),
        _check(table, "deleted_at_set", "is_deleted = (deleted_at IS NOT NULL)"),
        _check(table, "version_positive", "version >= 1"),
    )
    op.create_index(f"ix_{table}_patient_id_is_deleted", table, ["patient_id", "is_deleted"])

    table = "schedule_versions"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_type", sa.String(20), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("schedule", postgresql.JSONB(), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("source_type", "source_id", "version", name=f"uq_{table}_source"),
        _check(table, "source_type", "source_type IN ('doctor_medication', 'personal_reminder')"),
        _check(table, "version_positive", "version >= 1"),
        _check(table, "interval_order", "effective_to IS NULL OR effective_to >= effective_from"),
    )
    op.create_index(
        f"uq_{table}_one_open",
        table,
        ["source_type", "source_id"],
        unique=True,
        postgresql_where=sa.text("effective_to IS NULL"),
    )

    table = "medication_adherence_logs"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_medication_id", sa.Uuid(), nullable=True),
        sa.Column("personal_reminder_id", sa.Uuid(), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("response", sa.String(10), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("client_operation_id", sa.Uuid(), nullable=False),
        sa.Column("schedule_version", sa.Integer(), nullable=False),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "patient_id", "users"),
        _fk(table, "doctor_medication_id", "doctor_medications"),
        _fk(table, "personal_reminder_id", "personal_reminders"),
        sa.UniqueConstraint("client_operation_id", name=op.f(f"uq_{table}_client_operation_id")),
        sa.UniqueConstraint(
            "doctor_medication_id",
            "scheduled_at",
            name=f"uq_{table}_doctor_medication_occurrence",
        ),
        sa.UniqueConstraint(
            "personal_reminder_id",
            "scheduled_at",
            name=f"uq_{table}_personal_reminder_occurrence",
        ),
        _check(table, "response", "response IN ('taken', 'skipped')"),
        _check(table, "one_source", "num_nonnulls(doctor_medication_id, personal_reminder_id) = 1"),
        _check(table, "schedule_version_positive", "schedule_version >= 1"),
    )
    op.create_index(f"ix_{table}_patient_id_scheduled_at", table, ["patient_id", "scheduled_at"])


def downgrade() -> None:
    # Dropping a table also drops its indexes.
    for table in (
        "medication_adherence_logs",
        "schedule_versions",
        "personal_reminders",
        "doctor_medications",
    ):
        op.drop_table(table)
