"""Doctor instructions (database design section 7; SRS FR-057–FR-065).

An instruction is written by one doctor for one patient, addressed either to the patient
or to the physiotherapist of one accepted referral. Its text lives in versions:

- plain text (FR-057): version 1 is created approved, so it is delivered at once;
- voice (FR-058–FR-064): the AI draft is an unapproved version that only the doctor
  sees; approving it delivers it (it becomes the current version).

An approved version is never changed or deleted (FR-062): editing a delivered
instruction adds a new approved version, and `current_version_id` moves to it. A
database trigger (migration 0008) refuses UPDATE and DELETE of an approved version.
Nothing here is hard-deleted.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

# The four fields of an instruction (FR-059). Plain text uses patient_instructions (to a
# patient) or rehab_instructions (to a physiotherapist), but any field may be filled.
CONTENT_FIELDS = ("goals", "patient_instructions", "rehab_instructions", "precautions")

MAX_AUDIO_BYTES = 25 * 1024 * 1024  # FR-058
MAX_AUDIO_SECONDS = 5 * 60  # FR-058


class RecipientRole(StrEnum):
    PATIENT = "patient"
    PHYSIOTHERAPIST = "physiotherapist"


class Origin(StrEnum):
    PLAIN_TEXT = "plain_text"
    VOICE_AI = "voice_ai"


class InstructionStatus(StrEnum):
    DRAFT = "draft"  # voice only: not delivered, only the doctor sees it
    APPROVED = "approved"  # delivered; the current version is what the recipient sees
    REJECTED = "rejected"  # voice only: the doctor discarded the draft


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Instruction(Base):
    __tablename__ = "instructions"
    __table_args__ = (
        CheckConstraint(
            "(recipient_role = 'physiotherapist') = (referral_id IS NOT NULL)",
            name="referral_iff_physiotherapist",
        ),
        CheckConstraint(
            "status <> 'approved' OR current_version_id IS NOT NULL",
            name="approved_has_current_version",
        ),
        Index("ix_instructions_patient_id", "patient_id"),
        Index("ix_instructions_referral_id", "referral_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    recipient_role: Mapped[str] = mapped_column(String(20))
    referral_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("referrals.id"))
    origin: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    # The approved version the recipient sees (null while a voice draft is not approved).
    # use_alter: the two tables point at each other, so this key is added after both.
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("instruction_versions.id", use_alter=True)
    )
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class InstructionVersion(Base):
    """One version of the text. Approved versions are immutable (trigger in 0008)."""

    __tablename__ = "instruction_versions"
    __table_args__ = (
        CheckConstraint("version_number >= 1", name="version_positive"),
        CheckConstraint("is_approved = (approved_at IS NOT NULL)", name="approved_at_iff_approved"),
        UniqueConstraint("instruction_id", "version_number", name="uq_instruction_versions_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    instruction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instructions.id"))
    version_number: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    is_approved: Mapped[bool] = mapped_column(Boolean, server_default=false())
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()


# --- Voice instructions (FR-058–FR-064) ----------------------------------------------


class VoiceStatus(StrEnum):
    """FR-060. The pipeline moves uploaded -> transcribing -> structuring -> draft_ready,
    or to failed at any step (error_stage says which)."""

    UPLOADED = "uploaded"
    TRANSCRIBING = "transcribing"
    STRUCTURING = "structuring"
    DRAFT_READY = "draft_ready"
    FAILED = "failed"


class VoiceStage(StrEnum):
    TRANSCRIPTION = "transcription"
    STRUCTURING = "structuring"


class VoiceRecording(Base):
    """The doctor's recording for one voice instruction (one recording per instruction;
    re-recording starts a new instruction). The audio file is in private storage until
    30 days after the instruction is approved or rejected (NFR-011); then the file is
    deleted, storage_key becomes null and audio_deleted_at is set."""

    __tablename__ = "voice_recordings"
    __table_args__ = (
        CheckConstraint("(status = 'failed') = (error_code IS NOT NULL)", name="error_iff_failed"),
        CheckConstraint(
            "storage_key IS NOT NULL OR audio_deleted_at IS NOT NULL", name="audio_or_deleted"
        ),
        Index("ix_voice_recordings_finalized_at", "finalized_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    instruction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instructions.id"), unique=True)
    storage_key: Mapped[str | None] = mapped_column(String(64))
    mime_type: Mapped[str] = mapped_column(String(40))
    duration_seconds: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    error_stage: Mapped[str | None] = mapped_column(String(20))
    error_code: Mapped[str | None] = mapped_column(String(40))
    # When the instruction was approved or rejected: the 30-day audio clock starts here.
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    audio_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    # Set by the service from clock.now() at every status change; a run that has not
    # moved for 10 minutes is shown as interrupted (the server stopped mid-run).
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Transcript(Base):
    """What the speech recognizer heard (raw_text) and the doctor's correction
    (edited_text, FR-061). Kept after the audio is deleted."""

    __tablename__ = "transcripts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    recording_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("voice_recordings.id"), unique=True)
    raw_text: Mapped[str] = mapped_column(String)
    edited_text: Mapped[str | None] = mapped_column(String)
    asr_provider: Mapped[str] = mapped_column(String(20))
    asr_model: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = _created_at()


class AiDraftRun(Base):
    """One question to the LLM and its raw answer, valid or not (supports FR-065)."""

    __tablename__ = "ai_draft_runs"
    __table_args__ = (Index("ix_ai_draft_runs_recording_id", "recording_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    recording_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("voice_recordings.id"))
    llm_provider: Mapped[str] = mapped_column(String(20))
    llm_model: Mapped[str] = mapped_column(String(120))
    prompt_version: Mapped[str] = mapped_column(String(20))
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    valid: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = _created_at()
