"""Account deactivation (FR-009, ADR-015). Not reversible in the MVP.

Built in steps (M1 decision 5); each milestone adds its part with tests:
- M1: block login and end every session (this file).
- M2: end the user's active care relationships, revoke their consents, and cancel the
  user's open invitations (this file).
- M6: cancel the user's referrals: a patient's or doctor's open ones (accepted too,
  because their relationships end), a physiotherapist's not yet accepted ones (FR-009).
All steps run in one transaction (database design, section 10). Records are kept.
"""

from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import ApiError
from app.core.roles import Role
from app.core.security import verify_password
from app.modules.auth.models import AccountState, User
from app.modules.auth.service import revoke_all_refresh_tokens
from app.modules.care.models import (
    CareRelationship,
    ConnectionInvitation,
    InvitationStatus,
    RelationshipStatus,
)
from app.modules.care.relationships import end_relationship
from app.modules.rehab.cascade import NOT_YET_ACCEPTED, cancel_open_referrals
from app.modules.rehab.models import CancelReason

VIA = "account_deactivation"


def deactivate_account(db: Session, user: User, password: str) -> None:
    if not verify_password(password, user.password_hash):
        raise ApiError(400, "wrong_password", "The password is incorrect.")

    user.account_state = AccountState.DEACTIVATED
    user.deactivated_at = datetime.now(UTC)
    # Invalidates every access token at once; login is refused for deactivated accounts.
    user.token_version += 1
    revoke_all_refresh_tokens(db, user.id)
    _cancel_referrals(db, user)
    _end_care_relationships(db, user)
    audit.record(
        db,
        actor_id=user.id,
        action="account.deactivated",
        resource_type="user",
        resource_id=user.id,
    )
    db.commit()


def _cancel_referrals(db: Session, user: User) -> None:
    """M6 step, before the relationships end, so the audit rows give the real reason."""
    reason = CancelReason.ACCOUNT_DEACTIVATED
    if user.role == Role.PATIENT:
        cancel_open_referrals(db, reason=reason, actor_id=user.id, patient_id=user.id)
    elif user.role == Role.DOCTOR:
        cancel_open_referrals(db, reason=reason, actor_id=user.id, doctor_id=user.id)
    else:
        # FR-009: only referrals not yet accepted. An accepted referral of a deactivated
        # physiotherapist stays accepted; the patient can end it (FR-056a).
        cancel_open_referrals(
            db,
            reason=reason,
            actor_id=user.id,
            physiotherapist_id=user.id,
            statuses=NOT_YET_ACCEPTED,
        )


def _end_care_relationships(db: Session, user: User) -> None:
    """M2 step: doctors lose access through ended relationships (SRS 6.6), and the user's
    open codes stop working. Same transaction as the rest of the deactivation."""
    relationships = db.scalars(
        select(CareRelationship)
        .where(
            or_(CareRelationship.patient_id == user.id, CareRelationship.doctor_id == user.id),
            CareRelationship.status == RelationshipStatus.ACTIVE,
        )
        .with_for_update()
    )
    for relationship in relationships:
        end_relationship(db, relationship, user, via=VIA)

    invitations = db.scalars(
        select(ConnectionInvitation)
        .where(
            ConnectionInvitation.initiator_id == user.id,
            ConnectionInvitation.status == InvitationStatus.PENDING,
        )
        .with_for_update()
    )
    for invitation in invitations:
        invitation.status = InvitationStatus.CANCELLED
        audit.record(
            db,
            actor_id=user.id,
            action="invitation.cancelled",
            resource_type="invitation",
            resource_id=invitation.id,
            details={"via": VIA},
        )
