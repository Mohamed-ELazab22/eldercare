"""Profile tables (database design section 1). One row per user, created at registration:
patients get a patient_profiles row; doctors and physiotherapists a provider_profiles row."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.profiles.specialties import ALL_SPECIALTIES

DEFAULT_TIMEZONE = "Africa/Cairo"
DEFAULT_LANGUAGE = "ar"

_specialty_list = ", ".join(f"'{code}'" for code in ALL_SPECIALTIES)


class VerificationStatus(StrEnum):
    """Whether a doctor or physiotherapist account may work with patients (ADR-042).

    PENDING: signed up publicly and not approved yet; refused every patient-related
        operation by core/access.py.
    APPROVED: approved by an operator (python -m app.approve_clinician), at sign-up when
        AUTO_APPROVE_CLINICIANS is on, or an account that existed before ADR-042.
    Approval does not verify qualifications (FR-007): accounts stay demo accounts.
    """

    PENDING = "pending"
    APPROVED = "approved"


class PatientProfile(Base):
    __tablename__ = "patient_profiles"
    __table_args__ = (
        CheckConstraint("gender IN ('male', 'female')", name="gender"),
        CheckConstraint("preferred_language IN ('ar', 'en')", name="preferred_language"),
        # An emergency contact needs both a name and a phone; relationship is optional
        # but only makes sense when a contact exists.
        CheckConstraint(
            "(emergency_contact_name IS NULL) = (emergency_contact_phone IS NULL)",
            name="emergency_contact_complete",
        ),
        CheckConstraint(
            "emergency_contact_relationship IS NULL OR emergency_contact_name IS NOT NULL",
            name="emergency_contact_relationship_needs_contact",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    gender: Mapped[str | None] = mapped_column(String(10))
    preferred_language: Mapped[str] = mapped_column(
        String(2), default=DEFAULT_LANGUAGE, server_default=DEFAULT_LANGUAGE
    )
    timezone: Mapped[str] = mapped_column(
        String(64), default=DEFAULT_TIMEZONE, server_default=DEFAULT_TIMEZONE
    )
    emergency_contact_name: Mapped[str | None] = mapped_column(String(120))
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(20))
    emergency_contact_relationship: Mapped[str | None] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ProviderProfile(Base):
    __tablename__ = "provider_profiles"
    __table_args__ = (
        CheckConstraint(f"specialty IN ({_specialty_list})", name="specialty"),
        # profile_completed is stored (fast directory filter) but can never disagree with
        # the fields it summarizes (FR-006: name, specialty, demo institution).
        CheckConstraint(
            "profile_completed = (length(btrim(full_name)) > 0"
            " AND specialty IS NOT NULL AND demo_institution IS NOT NULL)",
            name="profile_completed_matches_fields",
        ),
        CheckConstraint(
            "verification_status IN ('pending', 'approved')", name="verification_status"
        ),
        CheckConstraint("syndicate_number ~ '^[0-9]{1,20}$'", name="syndicate_number_digits"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    specialty: Mapped[str | None] = mapped_column(String(40))
    demo_institution: Mapped[str | None] = mapped_column(String(120))
    # Always true in the MVP: professionals are demonstration accounts (FR-007).
    is_demo_account: Mapped[bool] = mapped_column(default=True, server_default="true")
    profile_completed: Mapped[bool] = mapped_column(default=False, server_default="false")
    # ADR-042: a public sign-up starts pending (no patient access) until approved.
    verification_status: Mapped[str] = mapped_column(
        String(20), default=VerificationStatus.PENDING, server_default=VerificationStatus.PENDING
    )
    # ADR-042: the syndicate registration number given at sign-up, digits only. Shown to
    # the operator who approves the account; it is not checked against any registry.
    # Empty for clinicians who signed up before it was asked.
    syndicate_number: Mapped[str | None] = mapped_column(String(20))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
