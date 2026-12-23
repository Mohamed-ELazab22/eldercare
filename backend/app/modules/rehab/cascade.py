"""Cancelling referrals when consent or an account goes away (FR-009, FR-056; the M6
gap check, ADR-030).

Consent scopes belong to the doctor–patient relationship; the physiotherapist has none
of their own. So without this module a patient could not cut off a physiotherapist
after acceptance. These rules close that gap:

- the patient revokes the referring doctor's `rehabilitation` scope -> that doctor's open
  referrals for the patient are cancelled (reason consent_revoked), accepted ones too;
- the relationship ends -> the same, with reason relationship_ended;
- an account is deactivated -> the patient's or doctor's open referrals, or the
  physiotherapist's referrals that are not yet accepted (FR-009), with reason
  account_deactivated.

Each cancelled referral goes through close_referral(), so shares are revoked and the
plan stops in the same transaction. Re-granting the scope later restores nothing: a new
referral is needed. The caller commits.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.modules.rehab.common import audit_referral, close_referral
from app.modules.rehab.models import OPEN_STATUSES, CancelReason, Referral, ReferralStatus

NOT_YET_ACCEPTED = (ReferralStatus.AWAITING_PATIENT_CONSENT, ReferralStatus.PENDING)


def cancel_open_referrals(
    db: Session,
    *,
    reason: CancelReason,
    actor_id: uuid.UUID,
    patient_id: uuid.UUID | None = None,
    doctor_id: uuid.UUID | None = None,
    physiotherapist_id: uuid.UUID | None = None,
    statuses: tuple[ReferralStatus, ...] = OPEN_STATUSES,
) -> int:
    """Cancel every referral in `statuses` that matches all the given people. Returns how
    many were cancelled."""
    query = select(Referral).where(Referral.status.in_([str(s) for s in statuses]))
    for column, value in (
        (Referral.patient_id, patient_id),
        (Referral.doctor_id, doctor_id),
        (Referral.physiotherapist_id, physiotherapist_id),
    ):
        if value is not None:
            query = query.where(column == value)
    # Sessions here do not autoflush: write pending changes first, so a referral this
    # transaction already closed (deactivation cancels before ending relationships) is
    # not found again as open.
    db.flush()
    referrals = db.scalars(query.order_by(Referral.created_at).with_for_update()).all()
    referrals = [r for r in referrals if r.status in statuses]
    now = clock.now()
    for referral in referrals:
        close_referral(db, referral, ReferralStatus.CANCELLED, "system", now, cancel_reason=reason)
        audit_referral(db, actor_id, "referral.cancelled", referral, reason=str(reason))
    return len(referrals)
