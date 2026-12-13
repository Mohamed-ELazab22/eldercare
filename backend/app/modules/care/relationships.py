"""Care relationships and consent scopes (FR-013–FR-016).

A relationship links one patient and one doctor. It shows the doctor nothing by itself
(BR-002): each data category needs an active consent row for its scope. Changes take
effect on the next request because the access policy reads these rows every time.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.roles import Role
from app.core.scopes import ALL_SCOPES, Scope
from app.modules.auth.models import User
from app.modules.care.models import CareRelationship, ConsentRecord
from app.modules.care.schemas import CounterpartOut, RelationshipOut, age_on
from app.modules.profiles.models import PatientProfile, ProviderProfile


def active_scopes(db: Session, relationship_id: uuid.UUID) -> list[Scope]:
    granted = set(
        db.scalars(
            select(ConsentRecord.scope).where(
                ConsentRecord.relationship_id == relationship_id,
                ConsentRecord.revoked_at.is_(None),
            )
        )
    )
    return [Scope(s) for s in ALL_SCOPES if s in granted]


def grant_scopes(
    db: Session, relationship: CareRelationship, scopes: list[Scope], actor_id: uuid.UUID
) -> None:
    """Add active consent rows and one audit row. The caller commits."""
    if not scopes:
        return
    for scope in scopes:
        db.add(ConsentRecord(relationship_id=relationship.id, scope=scope))
    audit.record(
        db,
        actor_id=actor_id,
        action="consent.granted",
        resource_type="relationship",
        resource_id=relationship.id,
        details={"scopes_granted": [str(s) for s in scopes]},
    )


def counterpart_for(db: Session, relationship: CareRelationship, viewer_id: uuid.UUID):
    """The other side of the relationship, as the viewer may see it."""
    if viewer_id == relationship.patient_id:
        doctor = db.get(ProviderProfile, relationship.doctor_id)
        return CounterpartOut(
            user_id=relationship.doctor_id,
            role=Role.DOCTOR,
            full_name=doctor.full_name,
            specialty=doctor.specialty,
            is_demo_account=doctor.is_demo_account,
        )
    patient = db.get(PatientProfile, relationship.patient_id)
    return CounterpartOut(
        user_id=relationship.patient_id,
        role=Role.PATIENT,
        full_name=patient.full_name,
        age=age_on(patient.date_of_birth, datetime.now(UTC).date()),
        gender=patient.gender,
    )


def relationship_out(db: Session, relationship: CareRelationship, viewer: User) -> RelationshipOut:
    return RelationshipOut(
        id=relationship.id,
        status=relationship.status,
        created_at=relationship.created_at,
        terminated_at=relationship.terminated_at,
        scopes=active_scopes(db, relationship.id) if relationship.is_active else [],
        counterpart=counterpart_for(db, relationship, viewer.id),
    )
