"""Care relationships and consent scopes (FR-013–FR-016).

A relationship links one patient and one doctor. It shows the doctor nothing by itself
(BR-002): each data category needs an active consent row for its scope. Changes take
effect on the next request because the access policy reads these rows every time.

M6: revoking the `rehabilitation` scope, or ending the relationship, also cancels that
doctor's open referrals for the patient, accepted ones included, so the physiotherapist
loses access at once (rehab/cascade.py; FR-056, ADR-030).
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import audit
from app.core.access import deny
from app.core.errors import ApiError
from app.core.roles import Role
from app.core.scopes import ALL_SCOPES, Scope
from app.modules.auth.models import User
from app.modules.care.models import CareRelationship, ConsentRecord, RelationshipStatus
from app.modules.care.schemas import CounterpartOut, RelationshipList, RelationshipOut, age_on
from app.modules.notifications import service as notifications
from app.modules.profiles.models import PatientProfile, ProviderProfile
from app.modules.rehab.cascade import cancel_open_referrals
from app.modules.rehab.models import CancelReason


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


def list_relationships(db: Session, user: User, include_ended: bool) -> RelationshipList:
    column = (
        CareRelationship.patient_id if user.role == Role.PATIENT else CareRelationship.doctor_id
    )
    query = select(CareRelationship).where(column == user.id)
    if not include_ended:
        query = query.where(CareRelationship.status == RelationshipStatus.ACTIVE)
    rows = db.scalars(query.order_by(CareRelationship.created_at.desc()))
    return RelationshipList(items=[relationship_out(db, row, user) for row in rows])


def _own_relationship(db: Session, user: User, relationship_id: uuid.UUID) -> CareRelationship:
    """Lock and return a relationship the user is part of. An unknown id is denied exactly
    like someone else's relationship, so ids cannot be probed."""
    relationship = db.scalar(
        select(CareRelationship).where(CareRelationship.id == relationship_id).with_for_update()
    )
    if relationship is None or user.id not in (relationship.patient_id, relationship.doctor_id):
        raise deny(
            user, "not_participant", resource_type="relationship", resource_id=relationship_id
        )
    if not relationship.is_active:
        raise ApiError(409, "relationship_ended", "This care relationship has ended.")
    return relationship


def _revoke(
    db: Session, relationship: CareRelationship, scopes: list[Scope] | None = None
) -> list[Scope]:
    """Set revoked_at on the active consents (all, or only `scopes`). Returns what was
    revoked. The caller commits."""
    current = active_scopes(db, relationship.id)
    revoked = current if scopes is None else [s for s in current if s in scopes]
    if revoked:
        db.execute(
            update(ConsentRecord)
            .where(
                ConsentRecord.relationship_id == relationship.id,
                ConsentRecord.scope.in_([str(s) for s in revoked]),
                ConsentRecord.revoked_at.is_(None),
            )
            .values(revoked_at=func.now())
        )
    return revoked


def set_scopes(
    db: Session, user: User, relationship_id: uuid.UUID, scopes: list[Scope]
) -> RelationshipOut:
    """The patient sends the full set of scopes the doctor should have (FR-015)."""
    relationship = _own_relationship(db, user, relationship_id)
    current = active_scopes(db, relationship.id)
    to_grant = [s for s in scopes if s not in current]
    to_revoke = [s for s in current if s not in scopes]

    if to_revoke:
        _revoke(db, relationship, to_revoke)
        audit.record(
            db,
            actor_id=user.id,
            action="consent.revoked",
            resource_type="relationship",
            resource_id=relationship.id,
            details={"scopes_revoked": [str(s) for s in to_revoke]},
        )
        if Scope.REHABILITATION in to_revoke:
            cancel_open_referrals(
                db,
                reason=CancelReason.CONSENT_REVOKED,
                actor_id=user.id,
                patient_id=relationship.patient_id,
                doctor_id=relationship.doctor_id,
            )
    grant_scopes(db, relationship, to_grant, actor_id=user.id)
    if to_grant or to_revoke:
        notifications.notify_consent_changed(db, relationship)
    db.commit()
    return relationship_out(db, relationship, user)


def end_relationship(
    db: Session, relationship: CareRelationship, actor: User, via: str | None = None
) -> None:
    """Terminate an active relationship and revoke its consents in the same transaction
    (database design section 10). The caller commits. Also used by deactivation.

    The doctor's open referrals for this patient are cancelled too (M6 gap check)."""
    revoked = _revoke(db, relationship)
    cancel_open_referrals(
        db,
        reason=(
            CancelReason.ACCOUNT_DEACTIVATED
            if via == "account_deactivation"
            else CancelReason.RELATIONSHIP_ENDED
        ),
        actor_id=actor.id,
        patient_id=relationship.patient_id,
        doctor_id=relationship.doctor_id,
    )
    relationship.status = RelationshipStatus.TERMINATED
    relationship.terminated_at = func.now()
    relationship.terminated_by_id = actor.id
    notifications.notify_relationship_ended(db, relationship, actor.id)
    details: dict[str, str | list[str]] = {}
    if revoked:
        details["scopes_revoked"] = [str(s) for s in revoked]
    if via is not None:
        details["via"] = via
    audit.record(
        db,
        actor_id=actor.id,
        action="relationship.terminated",
        resource_type="relationship",
        resource_id=relationship.id,
        details=details,
    )


def terminate(db: Session, user: User, relationship_id: uuid.UUID) -> RelationshipOut:
    """Either side may end the relationship (FR-015). The doctor loses access on the next
    request; linking again later needs a new invitation."""
    relationship = _own_relationship(db, user, relationship_id)
    end_relationship(db, relationship, user)
    db.commit()
    db.refresh(relationship)
    return relationship_out(db, relationship, user)
