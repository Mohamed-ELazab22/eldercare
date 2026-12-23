"""Referral and rehabilitation tables (database design section 6; SRS FR-047–FR-056a;
ADR-030).

Nothing here is ever hard-deleted:
- a referral only changes status (transitions.py holds the allowed moves);
- a document share is revoked, not removed;
- an exercise is ended (is_active = false), and its history stays in exercise_versions
  and schedule_versions;
- progress-report versions and doctor comments are append-only (a database trigger
  refuses UPDATE and DELETE on progress_report_versions).

There is no "not recorded" row: an exercise occurrence without an answer is derived as
due or not recorded, exactly as for medications (SRS 6.5, BR-010).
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
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ReferralStatus(StrEnum):
    AWAITING_PATIENT_CONSENT = "awaiting_patient_consent"
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


OPEN_STATUSES = (
    ReferralStatus.AWAITING_PATIENT_CONSENT,
    ReferralStatus.PENDING,
    ReferralStatus.ACCEPTED,
)
FINAL_STATUSES = (ReferralStatus.REJECTED, ReferralStatus.CANCELLED, ReferralStatus.COMPLETED)


class CancelReason(StrEnum):
    DOCTOR_CANCELLED = "doctor_cancelled"
    PATIENT_DECLINED = "patient_declined"
    PATIENT_ENDED = "patient_ended"  # FR-056a, "End rehabilitation"
    CONSENT_REVOKED = "consent_revoked"  # the referring doctor's rehabilitation scope
    RELATIONSHIP_ENDED = "relationship_ended"
    ACCOUNT_DEACTIVATED = "account_deactivated"


class ShareStatus(StrEnum):
    PROPOSED = "proposed"  # attached by the doctor, not yet confirmed by the patient
    ACTIVE = "active"  # confirmed by the patient at consent
    REVOKED = "revoked"  # unticked at consent, or the referral ended


class PlanStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ExerciseResponse(StrEnum):
    COMPLETED = "completed"  # shown as "Done"
    SKIPPED = "skipped"  # shown as "Not done"


class Difficulty(StrEnum):
    EASY = "easy"
    OK = "ok"
    HARD = "hard"


class ReportType(StrEnum):
    PROGRESS_NOTE = "progress_note"
    FINAL_REPORT = "final_report"


def _values(enum: type[StrEnum]) -> str:
    return ", ".join(f"'{item}'" for item in enum)


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _updated_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Referral(Base):
    __tablename__ = "referrals"
    __table_args__ = (
        CheckConstraint(f"status IN ({_values(ReferralStatus)})", name="status"),
        CheckConstraint(
            f"cancel_reason IS NULL OR cancel_reason IN ({_values(CancelReason)})",
            name="cancel_reason",
        ),
        CheckConstraint("(status = 'cancelled') = (cancel_reason IS NOT NULL)", name="cancel_set"),
        CheckConstraint(
            "(status = 'rejected') = (rejection_reason IS NOT NULL)", name="rejection_set"
        ),
        CheckConstraint(
            "num_nonnulls(patient_id, doctor_id, physiotherapist_id) = 3"
            " AND patient_id <> doctor_id AND patient_id <> physiotherapist_id"
            " AND doctor_id <> physiotherapist_id",
            name="three_people",
        ),
        # One open referral at a time for the same patient and physiotherapist.
        Index(
            "uq_referrals_one_open",
            "patient_id",
            "physiotherapist_id",
            unique=True,
            postgresql_where=("status IN ('awaiting_patient_consent', 'pending', 'accepted')"),
        ),
        Index("ix_referrals_patient_id_status", "patient_id", "status"),
        Index("ix_referrals_physiotherapist_id_status", "physiotherapist_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    physiotherapist_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(1000))
    goals: Mapped[str | None] = mapped_column(String(1000))
    precautions: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(
        String(30),
        default=ReferralStatus.AWAITING_PATIENT_CONSENT,
        server_default=ReferralStatus.AWAITING_PATIENT_CONSENT,
    )
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    cancel_reason: Mapped[str | None] = mapped_column(String(30))
    patient_consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set once, when the physiotherapist accepts; it stays after the referral ends, so the
    # access policy knows whether the physiotherapist ever had full access.
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class ReferralDocumentShare(Base):
    __tablename__ = "referral_document_shares"
    __table_args__ = (
        CheckConstraint(f"status IN ({_values(ShareStatus)})", name="status"),
        CheckConstraint("(status = 'revoked') = (revoked_at IS NOT NULL)", name="revoked_at_set"),
        UniqueConstraint("referral_id", "document_id", name="uq_referral_document_shares_pair"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    referral_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("referrals.id"))
    # A document may still be deleted by its uploader (BR-014); its share rows go with it.
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medical_documents.id", ondelete="CASCADE")
    )
    status: Mapped[str] = mapped_column(
        String(10), default=ShareStatus.PROPOSED, server_default=ShareStatus.PROPOSED
    )
    created_at: Mapped[datetime] = _created_at()
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RehabPlan(Base):
    __tablename__ = "rehab_plans"
    __table_args__ = (CheckConstraint(f"status IN ({_values(PlanStatus)})", name="status"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    referral_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("referrals.id"), unique=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    physiotherapist_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(200))
    goals: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(
        String(10), default=PlanStatus.ACTIVE, server_default=PlanStatus.ACTIVE
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class Exercise(Base):
    """Current values only. Every version is in exercise_versions (content) and
    schedule_versions (schedule, source_type 'exercise'), with the same number."""

    __tablename__ = "exercises"
    __table_args__ = (
        CheckConstraint("sets BETWEEN 1 AND 20", name="sets_range"),
        CheckConstraint("repetitions BETWEEN 1 AND 100", name="repetitions_range"),
        CheckConstraint(
            "hold_seconds IS NULL OR hold_seconds BETWEEN 1 AND 600", name="hold_range"
        ),
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_exercises_plan_id", "plan_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rehab_plans.id"))
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(200))
    sets: Mapped[int] = mapped_column(Integer)
    repetitions: Mapped[int] = mapped_column(Integer)
    hold_seconds: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(String(1000))
    schedule: Mapped[dict[str, Any]] = mapped_column(JSONB)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class ExerciseVersion(Base):
    """What the exercise said during [effective_from, effective_to). Rows are added and
    closed, never rewritten, like schedule_versions."""

    __tablename__ = "exercise_versions"
    __table_args__ = (
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from", name="interval_order"
        ),
        UniqueConstraint("exercise_id", "version", name="uq_exercise_versions_exercise_version"),
        Index(
            "uq_exercise_versions_one_open",
            "exercise_id",
            unique=True,
            postgresql_where="effective_to IS NULL",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    exercise_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exercises.id"))
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200))
    sets: Mapped[int] = mapped_column(Integer)
    repetitions: Mapped[int] = mapped_column(Integer)
    hold_seconds: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(String(1000))
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()


class ExerciseAdherenceLog(Base):
    """One patient answer to one exercise occurrence. Never updated or deleted."""

    __tablename__ = "exercise_adherence_logs"
    __table_args__ = (
        CheckConstraint(f"response IN ({_values(ExerciseResponse)})", name="response"),
        CheckConstraint("pain_level IS NULL OR pain_level BETWEEN 0 AND 10", name="pain_range"),
        CheckConstraint(
            f"difficulty IS NULL OR difficulty IN ({_values(Difficulty)})", name="difficulty"
        ),
        # Pain and difficulty belong to a Done answer only (ADR-030).
        CheckConstraint(
            "response = 'completed' OR (pain_level IS NULL AND difficulty IS NULL)",
            name="ratings_only_when_done",
        ),
        CheckConstraint("schedule_version >= 1", name="schedule_version_positive"),
        UniqueConstraint(
            "exercise_id", "scheduled_at", name="uq_exercise_adherence_logs_occurrence"
        ),
        Index("ix_exercise_adherence_logs_patient_id_scheduled_at", "patient_id", "scheduled_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    exercise_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exercises.id"))
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # UTC
    response: Mapped[str] = mapped_column(String(10))
    pain_level: Mapped[int | None] = mapped_column(Integer)
    difficulty: Mapped[str | None] = mapped_column(String(10))
    responded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    client_operation_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    schedule_version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created_at()


class ProgressReport(Base):
    __tablename__ = "progress_reports"
    __table_args__ = (
        CheckConstraint(f"report_type IN ({_values(ReportType)})", name="report_type"),
        Index("ix_progress_reports_plan_id", "plan_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rehab_plans.id"))
    physiotherapist_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    report_type: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = _created_at()


class ProgressReportVersion(Base):
    """Append-only (trigger in migration 0007): a change is a new row, never an edit."""

    __tablename__ = "progress_report_versions"
    __table_args__ = (
        CheckConstraint("version >= 1", name="version_positive"),
        UniqueConstraint("report_id", "version", name="uq_progress_report_versions_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("progress_reports.id"))
    version: Mapped[int] = mapped_column(Integer)
    summary: Mapped[str] = mapped_column(String(4000))
    observations: Mapped[str | None] = mapped_column(String(4000))
    created_at: Mapped[datetime] = _created_at()


class ReportComment(Base):
    """A doctor's comment on a report (FR-055). Append-only: no edit, no delete."""

    __tablename__ = "report_comments"
    __table_args__ = (Index("ix_report_comments_report_id", "report_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("progress_reports.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(String(2000))
    created_at: Mapped[datetime] = _created_at()
