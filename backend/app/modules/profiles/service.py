"""Profile rules (FR-005, FR-006, FR-010)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import deny
from app.core.errors import ApiError
from app.core.roles import Role
from app.modules.auth.models import AccountState, User
from app.modules.medications.timezone_change import rezone_schedules
from app.modules.profiles.models import PatientProfile, ProviderProfile, VerificationStatus
from app.modules.profiles.schemas import (
    EmergencyContact,
    PatientProfileOut,
    PatientProfileUpdate,
    PhysiotherapistDirectory,
    PhysiotherapistOut,
    ProviderProfileOut,
    ProviderProfileUpdate,
)
from app.modules.profiles.specialties import SPECIALTIES_BY_ROLE


def _patient_out(user: User, profile: PatientProfile) -> PatientProfileOut:
    contact = None
    if profile.emergency_contact_name is not None:
        contact = EmergencyContact(
            name=profile.emergency_contact_name,
            phone=profile.emergency_contact_phone,
            relationship=profile.emergency_contact_relationship,
        )
    return PatientProfileOut(
        user_id=user.id,
        email=user.email,
        role=user.role,
        full_name=profile.full_name,
        date_of_birth=profile.date_of_birth,
        gender=profile.gender,
        preferred_language=profile.preferred_language,
        timezone=profile.timezone,
        emergency_contact=contact,
    )


def _provider_out(user: User, profile: ProviderProfile) -> ProviderProfileOut:
    return ProviderProfileOut(
        user_id=user.id,
        email=user.email,
        role=user.role,
        full_name=profile.full_name,
        specialty=profile.specialty,
        demo_institution=profile.demo_institution,
        is_demo_account=profile.is_demo_account,
        profile_completed=profile.profile_completed,
        verification_status=profile.verification_status,
    )


def get_my_profile(db: Session, user: User) -> PatientProfileOut | ProviderProfileOut:
    if user.role == Role.PATIENT:
        return _patient_out(user, db.get(PatientProfile, user.id))
    return _provider_out(user, db.get(ProviderProfile, user.id))


def update_patient_profile(
    db: Session, user: User, data: PatientProfileUpdate
) -> PatientProfileOut:
    profile = db.get(PatientProfile, user.id)
    changes = data.model_dump(include=data.model_fields_set)

    if "emergency_contact" in changes:
        contact = changes.pop("emergency_contact") or {}  # None clears the contact
        profile.emergency_contact_name = contact.get("name")
        profile.emergency_contact_phone = contact.get("phone")
        profile.emergency_contact_relationship = contact.get("relationship")
    new_timezone = changes.get("timezone")
    if new_timezone is not None and new_timezone != profile.timezone:
        # Running medication schedules continue in the new zone from now on (SRS 6.5).
        rezone_schedules(db, user.id, new_timezone)
    for field, value in changes.items():
        setattr(profile, field, value)

    db.commit()
    return _patient_out(user, profile)


def update_provider_profile(
    db: Session, user: User, data: ProviderProfileUpdate
) -> ProviderProfileOut:
    profile = db.get(ProviderProfile, user.id)
    changes = data.model_dump(include=data.model_fields_set)

    specialty = changes.get("specialty")
    if specialty is not None and specialty not in SPECIALTIES_BY_ROLE[user.role]:
        raise ApiError(
            422,
            "invalid_specialty",
            "This specialty is not available for your role.",
            {"allowed": list(SPECIALTIES_BY_ROLE[user.role])},
        )
    for field, value in changes.items():
        setattr(profile, field, value)
    profile.profile_completed = bool(
        profile.full_name.strip() and profile.specialty and profile.demo_institution
    )

    db.commit()
    return _provider_out(user, profile)


def ensure_provider_profile_completed(db: Session, user: User) -> None:
    """FR-006 gate: a doctor or physiotherapist must complete the profile before joining
    relationships (M2) or referrals (M6). Those milestones call this before acting."""
    profile = db.get(ProviderProfile, user.id)
    if profile is None or not profile.profile_completed:
        # A 403 like any other: audited through the access policy (NFR-004).
        raise deny(
            user,
            "profile_incomplete",
            resource_type="profile",
            resource_id=user.id,
            code="profile_incomplete",
            message="Complete your profile (name, specialty, demo institution) first.",
        )


def _escape_like(text: str) -> str:
    # Treat % and _ typed by the user as normal characters, not wildcards.
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_physiotherapists(
    db: Session, q: str | None, specialty: str | None, limit: int, offset: int
) -> PhysiotherapistDirectory:
    """FR-010: active, approved physiotherapists with completed profiles, searchable by
    name. A pending physiotherapist is never listed (ADR-042)."""
    conditions = [
        User.role == Role.PHYSIOTHERAPIST,
        User.account_state == AccountState.ACTIVE,
        ProviderProfile.profile_completed.is_(True),
        ProviderProfile.verification_status == VerificationStatus.APPROVED,
    ]
    if q:
        conditions.append(ProviderProfile.full_name.ilike(f"%{_escape_like(q)}%", escape="\\"))
    if specialty:
        conditions.append(ProviderProfile.specialty == specialty)

    base = select(ProviderProfile).join(User, User.id == ProviderProfile.user_id).where(*conditions)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    ordered = base.order_by(ProviderProfile.full_name, ProviderProfile.user_id)
    rows = db.scalars(ordered.limit(limit).offset(offset)).all()
    items = [
        PhysiotherapistOut(
            user_id=row.user_id,
            full_name=row.full_name,
            specialty=row.specialty,
            demo_institution=row.demo_institution,
            is_demo_account=row.is_demo_account,
        )
        for row in rows
    ]
    return PhysiotherapistDirectory(items=items, total=total)
