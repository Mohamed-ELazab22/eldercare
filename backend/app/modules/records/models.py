"""Medical record tables (database design section 3; SRS FR-019–FR-025).

Every row belongs to one patient and keeps who recorded it (BR-001). The recorder never
changes; only the recorder may edit (BR-013). `recorder_id` and `recorder_role` give the
services one name for this in every table, whatever the column is called.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.roles import Role

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024  # 10 MB (FR-024)

# A patient records only for themself, so the role and the ids must agree.
_RECORDER_MATCHES_ROLE = "(recorder_role = 'patient') = (recorded_by_id = patient_id)"


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _updated_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class MedicalHistoryEntry(Base):
    __tablename__ = "medical_history"
    __table_args__ = (
        CheckConstraint(
            "category IN ('chronic_condition', 'previous_condition', 'surgery')", name="category"
        ),
        CheckConstraint("recorder_role IN ('patient', 'doctor')", name="recorder_role"),
        CheckConstraint(_RECORDER_MATCHES_ROLE, name="recorder_matches_role"),
        Index("ix_medical_history_patient_id_created_at", "patient_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    category: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(1000))
    onset_date: Mapped[date | None] = mapped_column(Date)
    recorded_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    recorder_role: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()

    @property
    def recorder_id(self) -> uuid.UUID:
        return self.recorded_by_id


class Diagnosis(Base):
    """Recorded by doctors only (FR-020)."""

    __tablename__ = "diagnoses"
    __table_args__ = (
        CheckConstraint("patient_id <> doctor_id", name="different_users"),
        Index("ix_diagnoses_patient_id_diagnosed_on", "patient_id", "diagnosed_on"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(String(2000))
    diagnosed_on: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()

    @property
    def recorder_id(self) -> uuid.UUID:
        return self.doctor_id

    @property
    def recorder_role(self) -> str:
        return Role.DOCTOR


class Allergy(Base):
    """Recorded by doctors only (FR-021). The safety check compares the allergen with
    the ingredients of a proposed medicine by name only (ADR-034, safety/allergies.py)."""

    __tablename__ = "allergies"
    __table_args__ = (
        CheckConstraint("severity IN ('mild', 'moderate', 'severe')", name="severity"),
        CheckConstraint("patient_id <> doctor_id", name="different_users"),
        Index("ix_allergies_patient_id_created_at", "patient_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    allergen: Mapped[str] = mapped_column(String(200))
    reaction: Mapped[str] = mapped_column(String(500))
    severity: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()

    @property
    def recorder_id(self) -> uuid.UUID:
        return self.doctor_id

    @property
    def recorder_role(self) -> str:
        return Role.DOCTOR


class VitalSign(Base):
    """`value` is {"systolic": 130, "diastolic": 85} for blood pressure and {"value": 72}
    for every other type. The limits (SRS 6.7) are checked in the service."""

    __tablename__ = "vital_signs"
    __table_args__ = (
        CheckConstraint(
            "vital_type IN ('blood_pressure', 'heart_rate', 'temperature',"
            " 'oxygen_saturation', 'weight')",
            name="vital_type",
        ),
        CheckConstraint("recorder_role IN ('patient', 'doctor')", name="recorder_role"),
        CheckConstraint(_RECORDER_MATCHES_ROLE, name="recorder_matches_role"),
        Index("ix_vital_signs_patient_id_measured_at", "patient_id", "measured_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    recorded_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    recorder_role: Mapped[str] = mapped_column(String(20))
    vital_type: Mapped[str] = mapped_column(String(20))
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()

    @property
    def recorder_id(self) -> uuid.UUID:
        return self.recorded_by_id


class MedicalDocument(Base):
    """Metadata only; the file is in private storage under `storage_key`, a random name
    that never leaves the backend (NFR-006)."""

    __tablename__ = "medical_documents"
    __table_args__ = (
        CheckConstraint(
            "mime_type IN ('application/pdf', 'image/jpeg', 'image/png')", name="mime_type"
        ),
        CheckConstraint(f"size_bytes BETWEEN 1 AND {MAX_DOCUMENT_BYTES}", name="size_bytes"),
        CheckConstraint("storage_key ~ '^[0-9a-f]{32}$'", name="storage_key_format"),
        Index("ix_medical_documents_patient_id_created_at", "patient_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    uploaded_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(120))
    mime_type: Mapped[str] = mapped_column(String(40))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(32), unique=True)
    created_at: Mapped[datetime] = _created_at()

    @property
    def recorder_id(self) -> uuid.UUID:
        return self.uploaded_by_id

    @property
    def recorder_role(self) -> str:
        # Only the patient and authorized doctors can upload (FR-024).
        return Role.PATIENT if self.uploaded_by_id == self.patient_id else Role.DOCTOR
