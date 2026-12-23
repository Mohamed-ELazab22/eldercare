"""Voice instructions (M7 PR 3): voice_recordings, transcripts, ai_draft_runs.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}")
    )


def upgrade() -> None:
    table = "voice_recordings"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("instruction_id", sa.Uuid(), nullable=False),
        sa.Column("storage_key", sa.String(64), nullable=True),
        sa.Column("mime_type", sa.String(40), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error_stage", sa.String(20), nullable=True),
        sa.Column("error_code", sa.String(40), nullable=True),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("audio_deleted_at", sa.DateTime(timezone=True), nullable=True),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.CheckConstraint(
            "status IN ('uploaded', 'transcribing', 'structuring', 'draft_ready', 'failed')",
            name=op.f("ck_voice_recordings_status"),
        ),
        sa.CheckConstraint(
            "error_stage IS NULL OR error_stage IN ('transcription', 'structuring')",
            name=op.f("ck_voice_recordings_error_stage"),
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)",
            name=op.f("ck_voice_recordings_error_iff_failed"),
        ),
        sa.CheckConstraint(
            "storage_key IS NOT NULL OR audio_deleted_at IS NOT NULL",
            name=op.f("ck_voice_recordings_audio_or_deleted"),
        ),
        sa.CheckConstraint(
            "duration_seconds BETWEEN 0 AND 300",
            name=op.f("ck_voice_recordings_duration_seconds"),
        ),
        _fk(table, "instruction_id", "instructions"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_voice_recordings")),
        sa.UniqueConstraint("instruction_id", name=op.f("uq_voice_recordings_instruction_id")),
    )
    op.create_index("ix_voice_recordings_finalized_at", table, ["finalized_at"])

    table = "transcripts"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recording_id", sa.Uuid(), nullable=False),
        sa.Column("raw_text", sa.String(), nullable=False),
        sa.Column("edited_text", sa.String(), nullable=True),
        sa.Column("asr_provider", sa.String(20), nullable=False),
        sa.Column("asr_model", sa.String(120), nullable=False),
        _timestamp("created_at"),
        _fk(table, "recording_id", "voice_recordings"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transcripts")),
        sa.UniqueConstraint("recording_id", name=op.f("uq_transcripts_recording_id")),
    )

    table = "ai_draft_runs"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recording_id", sa.Uuid(), nullable=False),
        sa.Column("llm_provider", sa.String(20), nullable=False),
        sa.Column("llm_model", sa.String(120), nullable=False),
        sa.Column("prompt_version", sa.String(20), nullable=False),
        sa.Column("output", postgresql.JSONB(), nullable=True),
        sa.Column("valid", sa.Boolean(), nullable=False),
        _timestamp("created_at"),
        _fk(table, "recording_id", "voice_recordings"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_draft_runs")),
    )
    op.create_index("ix_ai_draft_runs_recording_id", table, ["recording_id"])


def downgrade() -> None:
    op.drop_index("ix_ai_draft_runs_recording_id", table_name="ai_draft_runs")
    op.drop_table("ai_draft_runs")
    op.drop_table("transcripts")
    op.drop_index("ix_voice_recordings_finalized_at", table_name="voice_recordings")
    op.drop_table("voice_recordings")
