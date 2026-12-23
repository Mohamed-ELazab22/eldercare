"""Connection invitations (FR-011–FR-013; M2 decisions 1–6).

A patient or a doctor creates a code valid for 48 hours. The other side enters it, sees
who sent it, and accepts or rejects. Only a patient–doctor pair can connect. Accepting
creates the relationship; the invitation itself never grants access (BR-002), only the
patient's scopes do.

Codes are looked up by value. Unknown, used and cancelled codes all give the same 404, so
the API does not tell which codes exist.
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.access import active_relationship, deny
from app.core.errors import ApiError
from app.core.roles import Role
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.care.models import (
    CareRelationship,
    ConnectionInvitation,
    InvitationStatus,
)
from app.modules.care.relationships import grant_scopes, relationship_out
from app.modules.care.schemas import (
    CODE_ALPHABET,
    CODE_LENGTH,
    InvitationList,
    InvitationOut,
    InvitationPreview,
    InviterOut,
    RelationshipOut,
    format_code,
)
from app.modules.notifications import service as notifications
from app.modules.profiles.models import PatientProfile, ProviderProfile
from app.modules.profiles.service import ensure_provider_profile_completed

VALID_FOR = timedelta(hours=48)
MAX_PENDING = 5
_PAIR = {Role.PATIENT: Role.DOCTOR, Role.DOCTOR: Role.PATIENT}


def _now() -> datetime:
    return datetime.now(UTC)


def _is_expired(invitation: ConnectionInvitation) -> bool:
    return invitation.status == InvitationStatus.PENDING and invitation.expires_at <= _now()


def _out(invitation: ConnectionInvitation) -> InvitationOut:
    return InvitationOut(
        id=invitation.id,
        code=format_code(invitation.code),
        status=InvitationStatus.EXPIRED if _is_expired(invitation) else invitation.status,
        proposed_scopes=invitation.proposed_scopes,
        expires_at=invitation.expires_at,
        created_at=invitation.created_at,
    )


def _not_found() -> ApiError:
    return ApiError(404, "invitation_not_found", "This code is not valid.")


def _new_code(db: Session) -> str:
    # 32^8 (about 10^12) possible codes; a clash with an existing code is very unlikely,
    # but we check anyway (the unique constraint is the final guard).
    for _ in range(5):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        exists = db.scalar(select(ConnectionInvitation.id).where(ConnectionInvitation.code == code))
        if exists is None:
            return code
    raise ApiError(503, "code_generation_failed", "Please try again.")


def create_invitation(
    db: Session, user: User, proposed_scopes: list[Scope] | None
) -> InvitationOut:
    if user.role == Role.DOCTOR:
        ensure_provider_profile_completed(db, user)  # FR-006
        if proposed_scopes is not None:
            raise ApiError(422, "scopes_not_allowed", "Only a patient can choose what to share.")

    pending = db.scalar(
        select(func.count())
        .select_from(ConnectionInvitation)
        .where(
            ConnectionInvitation.initiator_id == user.id,
            ConnectionInvitation.status == InvitationStatus.PENDING,
            ConnectionInvitation.expires_at > _now(),
        )
    )
    if pending >= MAX_PENDING:
        raise ApiError(
            409,
            "too_many_invitations",
            f"You already have {MAX_PENDING} open invitations. Cancel one first.",
        )

    invitation = ConnectionInvitation(
        initiator_id=user.id,
        code=_new_code(db),
        proposed_scopes=[str(s) for s in proposed_scopes] if proposed_scopes is not None else None,
        expires_at=_now() + VALID_FOR,
    )
    db.add(invitation)
    db.flush()
    details = {}
    if proposed_scopes:
        details["scopes"] = [str(s) for s in proposed_scopes]
    audit.record(
        db,
        actor_id=user.id,
        action="invitation.created",
        resource_type="invitation",
        resource_id=invitation.id,
        details=details,
    )
    db.commit()
    return _out(invitation)


def list_my_invitations(db: Session, user: User) -> InvitationList:
    rows = db.scalars(
        select(ConnectionInvitation)
        .where(ConnectionInvitation.initiator_id == user.id)
        .order_by(ConnectionInvitation.created_at.desc())
        .limit(50)
    )
    return InvitationList(items=[_out(row) for row in rows])


def cancel_invitation(db: Session, user: User, invitation_id: uuid.UUID) -> InvitationOut:
    invitation = db.scalar(
        select(ConnectionInvitation)
        .where(ConnectionInvitation.id == invitation_id)
        .with_for_update()
    )
    # Someone else's invitation looks the same as a missing one.
    if invitation is None or invitation.initiator_id != user.id:
        raise ApiError(404, "invitation_not_found", "Invitation not found.")
    if invitation.status != InvitationStatus.PENDING or _is_expired(invitation):
        raise ApiError(409, "invitation_not_pending", "This invitation is no longer open.")

    invitation.status = InvitationStatus.CANCELLED
    audit.record(
        db,
        actor_id=user.id,
        action="invitation.cancelled",
        resource_type="invitation",
        resource_id=invitation.id,
    )
    db.commit()
    return _out(invitation)


def _mark_expired_independently(invitation_id: uuid.UUID, user: User) -> None:
    """The code has run out of time: record that, then the request fails with 410.

    This is a "write, then fail" case, so it uses its own short transaction (the request's
    session is rolled back on the error). The request holds no lock on the invitation
    at this point, so the two transactions cannot block each other.
    """
    with audit.independent_session() as session:
        session.execute(
            update(ConnectionInvitation)
            .where(
                ConnectionInvitation.id == invitation_id,
                ConnectionInvitation.status == InvitationStatus.PENDING,
            )
            .values(status=InvitationStatus.EXPIRED)
        )
        audit.record(
            session,
            actor_id=user.id,
            action="invitation.expired",
            resource_type="invitation",
            resource_id=invitation_id,
        )


def _find_open(db: Session, user: User, code: str, *, lock: bool) -> ConnectionInvitation:
    """Find an open invitation the user may answer, or raise 404 / 410 / 403."""
    # First read without a lock, so an expired code can be marked from another session.
    invitation = db.scalar(select(ConnectionInvitation).where(ConnectionInvitation.code == code))
    if invitation is None or invitation.status != InvitationStatus.PENDING:
        raise _not_found()
    if _is_expired(invitation):
        _mark_expired_independently(invitation.id, user)
        raise ApiError(410, "invitation_expired", "This code has expired. Ask for a new one.")

    initiator = db.get(User, invitation.initiator_id)
    if initiator is None or not initiator.is_active:
        raise _not_found()
    # Patient codes are for doctors and doctor codes for patients (decision 2). The same
    # role, including your own code, is refused and audited like any other 403.
    if _PAIR.get(initiator.role) != user.role:
        raise deny(
            user,
            "invitation_role_mismatch",
            resource_type="invitation",
            resource_id=invitation.id,
            message="This code is not meant for your account type.",
        )

    if lock:
        # Lock the row so two people cannot accept or answer the same code at once.
        db.refresh(invitation, with_for_update=True)
        if invitation.status != InvitationStatus.PENDING:
            raise _not_found()
    return invitation


def preview_invitation(db: Session, user: User, code: str) -> InvitationPreview:
    invitation = _find_open(db, user, code, lock=False)
    initiator = db.get(User, invitation.initiator_id)
    if initiator.role == Role.DOCTOR:
        doctor = db.get(ProviderProfile, initiator.id)
        inviter = InviterOut(
            role=Role.DOCTOR,
            full_name=doctor.full_name,
            specialty=doctor.specialty,
            is_demo_account=doctor.is_demo_account,
        )
    else:
        # Before accepting, a doctor sees only the patient's name (decision 4).
        patient = db.get(PatientProfile, initiator.id)
        inviter = InviterOut(role=Role.PATIENT, full_name=patient.full_name)
    return InvitationPreview(
        inviter=inviter,
        proposed_scopes=invitation.proposed_scopes,
        expires_at=invitation.expires_at,
    )


def accept_invitation(
    db: Session, user: User, code: str, scopes: list[Scope] | None
) -> RelationshipOut:
    if user.role == Role.DOCTOR:
        ensure_provider_profile_completed(db, user)  # FR-006
        if scopes is not None:
            raise ApiError(422, "scopes_not_allowed", "Only a patient can choose what to share.")

    invitation = _find_open(db, user, code, lock=True)
    if user.role == Role.PATIENT:
        patient_id, doctor_id = user.id, invitation.initiator_id
        granted = scopes or []
    else:
        patient_id, doctor_id = invitation.initiator_id, user.id
        granted = [Scope(s) for s in invitation.proposed_scopes or []]

    if active_relationship(db, patient_id, doctor_id) is not None:
        raise ApiError(409, "already_linked", "You are already connected.")

    relationship = CareRelationship(patient_id=patient_id, doctor_id=doctor_id)
    db.add(relationship)
    invitation.status = InvitationStatus.ACCEPTED
    invitation.accepted_by_id = user.id
    try:
        db.flush()
    except IntegrityError as exc:
        # Another request linked the same pair a moment ago (partial unique index).
        db.rollback()
        raise ApiError(409, "already_linked", "You are already connected.") from exc

    audit.record(
        db,
        actor_id=user.id,
        action="invitation.accepted",
        resource_type="invitation",
        resource_id=invitation.id,
        details={"relationship_id": str(relationship.id)},
    )
    # Scopes are always given by the patient: chosen now, or attached to their invitation.
    grant_scopes(db, relationship, granted, actor_id=patient_id)
    notifications.notify_invitation_accepted(db, invitation.initiator_id, user.id, relationship.id)
    db.commit()
    return relationship_out(db, relationship, user)


def reject_invitation(db: Session, user: User, code: str) -> None:
    invitation = _find_open(db, user, code, lock=True)
    invitation.status = InvitationStatus.REJECTED
    audit.record(
        db,
        actor_id=user.id,
        action="invitation.rejected",
        resource_type="invitation",
        resource_id=invitation.id,
    )
    db.commit()
