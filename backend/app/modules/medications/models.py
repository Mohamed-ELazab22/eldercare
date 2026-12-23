"""Medication tables (database design section 4; SRS FR-027–FR-037).

Doctor-managed medications and personal reminders are separate tables on purpose
(FR-031, BR-006): a personal reminder can never be shown as a prescription.

There is no "not recorded" row anywhere: an occurrence without an adherence log row is
derived as due or not recorded (SRS 6.5, BR-010).
"""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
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


class MedicationStatus(StrEnum):
    ACTIVE = "active"
    STOPPED = "stopped"  # "completed" is derived from end_date, never stored


class MappingStatus(StrEnum):
    MAPPED = "mapped"  # linked to a catalog product (M5)
    UNMAPPED = "unmapped"  # free-text name only (all M4 medications, and free text in M5)


class Response(StrEnum):
    TAKEN = "taken"
    SKIPPED = "skipped"


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _updated_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class DoctorMedication(Base):
    """Prescribed by `doctor_id`; only that doctor edits or stops it (BR-016) and the
    patient never changes it (BR-005). `schedule`, `start_date` and `end_date` are the
    current schedule version; earlier versions are in schedule_versions."""

    __tablename__ = "doctor_medications"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'stopped')", name="status"),
        CheckConstraint("mapping_status IN ('mapped', 'unmapped')", name="mapping_status"),
        CheckConstraint("patient_id <> doctor_id", name="different_users"),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="date_order"),
        CheckConstraint("(status = 'stopped') = (stopped_at IS NOT NULL)", name="stopped_at_set"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "(mapping_status = 'mapped') = (catalog_product_id IS NOT NULL)",
            name="mapped_has_product",
        ),
        Index("ix_doctor_medications_patient_id_status", "patient_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    entered_name: Mapped[str] = mapped_column(String(200))
    # M5: the confirmed catalog product (NULL for free text), and the safety check this
    # medication was saved or linked with (NULL for M4 medications). use_alter: the two
    # tables refer to each other, so this foreign key is added after both exist.
    catalog_product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("catalog_products.id"))
    safety_check_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("safety_checks.id", use_alter=True)
    )
    mapping_status: Mapped[str] = mapped_column(
        String(10), default=MappingStatus.UNMAPPED, server_default=MappingStatus.UNMAPPED
    )
    dosage: Mapped[str] = mapped_column(String(200))
    instructions: Mapped[str | None] = mapped_column(String(1000))
    schedule: Mapped[dict[str, Any]] = mapped_column(JSONB)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(
        String(10), default=MedicationStatus.ACTIVE, server_default=MedicationStatus.ACTIVE
    )
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stopped_reason: Mapped[str | None] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class PersonalReminder(Base):
    """Created by the patient for personal tracking; never a prescription (BR-006).
    Deleting only marks it deleted, so its adherence history stays (SRS 6.5 rule 5)."""

    __tablename__ = "personal_reminders"
    __table_args__ = (
        CheckConstraint("is_deleted = (deleted_at IS NOT NULL)", name="deleted_at_set"),
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_personal_reminders_patient_id_is_deleted", "patient_id", "is_deleted"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    medication_name: Mapped[str] = mapped_column(String(200))
    # M5 decision 10: optional link to a catalog product, so a shared reminder can be
    # included in doctors' safety checks. The patient's own name stays as typed.
    catalog_product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("catalog_products.id"))
    dosage_note: Mapped[str | None] = mapped_column(String(200))
    schedule: Mapped[dict[str, Any]] = mapped_column(JSONB)
    shared_with_doctors: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class MedicationAdherenceLog(Base):
    """One patient response to one occurrence. Never updated or deleted (BR-017).

    The two UNIQUE constraints give each occurrence at most one response; the UNIQUE
    client_operation_id makes a repeated request recognisable (FR-037)."""

    __tablename__ = "medication_adherence_logs"
    __table_args__ = (
        CheckConstraint("response IN ('taken', 'skipped')", name="response"),
        CheckConstraint(
            "num_nonnulls(doctor_medication_id, personal_reminder_id) = 1", name="one_source"
        ),
        CheckConstraint("schedule_version >= 1", name="schedule_version_positive"),
        UniqueConstraint(
            "doctor_medication_id",
            "scheduled_at",
            name="uq_medication_adherence_logs_doctor_medication_occurrence",
        ),
        UniqueConstraint(
            "personal_reminder_id",
            "scheduled_at",
            name="uq_medication_adherence_logs_personal_reminder_occurrence",
        ),
        Index("ix_medication_adherence_logs_patient_id_scheduled_at", "patient_id", "scheduled_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    doctor_medication_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("doctor_medications.id")
    )
    personal_reminder_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("personal_reminders.id")
    )
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # UTC
    response: Mapped[str] = mapped_column(String(10))
    responded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    client_operation_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    schedule_version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created_at()
