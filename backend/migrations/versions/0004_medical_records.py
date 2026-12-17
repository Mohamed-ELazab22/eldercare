"""Medical records (M3): medical_history, diagnoses, allergies, vital_signs,
medical_documents.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RECORDER_MATCHES_ROLE = "(recorder_role = 'patient') = (recorded_by_id = patient_id)"
MAX_DOCUMENT_BYTES = 10485760  # frozen copy of the 10 MB limit (FR-024)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _user_fk(table: str, column: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], ["users.id"], name=op.f(f"fk_{table}_{column}_users"))


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def upgrade() -> None:
    table = "medical_history"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("description", sa.String(1000), nullable=False),
        sa.Column("onset_date", sa.Date(), nullable=True),
        sa.Column("recorded_by_id", sa.Uuid(), nullable=False),
        sa.Column("recorder_role", sa.String(20), nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _user_fk(table, "patient_id"),
        _user_fk(table, "recorded_by_id"),
        _check(
            table, "category", "category IN ('chronic_condition', 'previous_condition', 'surgery')"
        ),
        _check(table, "recorder_role", "recorder_role IN ('patient', 'doctor')"),
        _check(table, "recorder_matches_role", RECORDER_MATCHES_ROLE),
    )
    op.create_index(f"ix_{table}_patient_id_created_at", table, ["patient_id", "created_at"])

    table = "diagnoses"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("notes", sa.String(2000), nullable=True),
        sa.Column("diagnosed_on", sa.Date(), nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _user_fk(table, "patient_id"),
        _user_fk(table, "doctor_id"),
        _check(table, "different_users", "patient_id <> doctor_id"),
    )
    op.create_index(f"ix_{table}_patient_id_diagnosed_on", table, ["patient_id", "diagnosed_on"])

    table = "allergies"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("allergen", sa.String(200), nullable=False),
        sa.Column("reaction", sa.String(500), nullable=False),
        sa.Column("severity", sa.String(10), nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _user_fk(table, "patient_id"),
        _user_fk(table, "doctor_id"),
        _check(table, "severity", "severity IN ('mild', 'moderate', 'severe')"),
        _check(table, "different_users", "patient_id <> doctor_id"),
    )
    op.create_index(f"ix_{table}_patient_id_created_at", table, ["patient_id", "created_at"])

    table = "vital_signs"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by_id", sa.Uuid(), nullable=False),
        sa.Column("recorder_role", sa.String(20), nullable=False),
        sa.Column("vital_type", sa.String(20), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _user_fk(table, "patient_id"),
        _user_fk(table, "recorded_by_id"),
        _check(
            table,
            "vital_type",
            "vital_type IN ('blood_pressure', 'heart_rate', 'temperature',"
            " 'oxygen_saturation', 'weight')",
        ),
        _check(table, "recorder_role", "recorder_role IN ('patient', 'doctor')"),
        _check(table, "recorder_matches_role", RECORDER_MATCHES_ROLE),
    )
    op.create_index(f"ix_{table}_patient_id_measured_at", table, ["patient_id", "measured_at"])

    table = "medical_documents"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("uploaded_by_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("mime_type", sa.String(40), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(32), nullable=False),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("storage_key", name=op.f(f"uq_{table}_storage_key")),
        _user_fk(table, "patient_id"),
        _user_fk(table, "uploaded_by_id"),
        _check(table, "mime_type", "mime_type IN ('application/pdf', 'image/jpeg', 'image/png')"),
        _check(table, "size_bytes", f"size_bytes BETWEEN 1 AND {MAX_DOCUMENT_BYTES}"),
        _check(table, "storage_key_format", "storage_key ~ '^[0-9a-f]{32}$'"),
    )
    op.create_index(f"ix_{table}_patient_id_created_at", table, ["patient_id", "created_at"])


def downgrade() -> None:
    # Dropping a table also drops its indexes. Stored files are not touched.
    for table in (
        "medical_documents",
        "vital_signs",
        "allergies",
        "diagnoses",
        "medical_history",
    ):
        op.drop_table(table)
