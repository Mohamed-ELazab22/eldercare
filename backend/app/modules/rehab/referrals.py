"""Referrals: create, view, and every status change (FR-047–FR-051, FR-056, FR-056a).

Access is decided in core/access.py (require_access for creating, require_referral for
everything after). This file adds the rules about one referral's state, through the
transition table (transitions.py), and what each caller is shown:

- ReferralOut for FULL (and PLAN_AND_REPORTS, without patient and documents);
- ReferralPreview before acceptance: reason, goals, precautions only (FR-049);
- ReferralClosed after an accepted referral was cancelled.

Documents: the doctor proposes some (needs the documents scope); the patient keeps or
unticks them when consenting; only kept ones become active shares, visible to the
physiotherapist only while the referral is accepted (M6 point B).
"""

import uuid

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.adapters.storage import StorageService
from app.core import audit, clock
from app.core.access import (
    ReferralAction,
    ReferralView,
    active_relationship,
    deny,
    has_active_consent,
    referral_view,
    require_access,
    require_referral,
)
from app.core.errors import ApiError
from app.core.roles import Role
from app.core.scopes import Scope
from app.modules.auth.models import AccountState, User
from app.modules.profiles.models import ProviderProfile, VerificationStatus
from app.modules.records.documents import file_for_download
from app.modules.records.models import MedicalDocument
from app.modules.rehab.common import (
    audit_read,
    audit_referral,
    close_referral,
    patient,
    provider,
)
from app.modules.rehab.models import (
    CancelReason,
    Referral,
    ReferralDocumentShare,
    ReferralStatus,
    RehabPlan,
    ShareStatus,
)
from app.modules.rehab.schemas import (
    AnyReferral,
    ReferralClosed,
    ReferralConsent,
    ReferralCreate,
    ReferralList,
    ReferralOut,
    ReferralPreview,
    ReferralReject,
    SharedDocumentOut,
)
from app.modules.rehab.transitions import Actor, ensure_allowed, refuse

# --- showing a referral -----------------------------------------------------------------


def _documents(
    db: Session, user: User, referral: Referral, view: ReferralView
) -> list[SharedDocumentOut] | None:
    """Which share rows the caller may see, or None for "may not see documents"."""
    if view != ReferralView.FULL:
        return None
    if user.role == Role.DOCTOR:
        relationship = active_relationship(db, referral.patient_id, user.id)
        if relationship is None or not has_active_consent(db, relationship.id, Scope.DOCUMENTS):
            return None
    query = (
        select(ReferralDocumentShare, MedicalDocument.title, MedicalDocument.mime_type)
        .join(MedicalDocument, MedicalDocument.id == ReferralDocumentShare.document_id)
        .where(ReferralDocumentShare.referral_id == referral.id)
        .order_by(MedicalDocument.title, MedicalDocument.id)
    )
    if user.role == Role.PHYSIOTHERAPIST:
        query = query.where(ReferralDocumentShare.status == ShareStatus.ACTIVE)
    return [
        SharedDocumentOut(
            document_id=share.document_id, title=title, mime_type=mime, status=share.status
        )
        for share, title, mime in db.execute(query)
    ]


def render(db: Session, user: User, referral: Referral, view: ReferralView) -> AnyReferral:
    if view == ReferralView.PREVIEW:
        return ReferralPreview(
            id=referral.id,
            status=referral.status,
            reason=referral.reason,
            goals=referral.goals,
            precautions=referral.precautions,
            rejection_reason=referral.rejection_reason,
            created_at=referral.created_at,
        )
    if view == ReferralView.REPORTS_ONLY:
        return ReferralClosed(id=referral.id, status=referral.status, closed_at=referral.closed_at)
    has_plan = (
        db.scalar(select(RehabPlan.id).where(RehabPlan.referral_id == referral.id)) is not None
    )
    return ReferralOut(
        view=view,
        id=referral.id,
        status=referral.status,
        reason=referral.reason,
        goals=referral.goals,
        precautions=referral.precautions,
        rejection_reason=referral.rejection_reason,
        cancel_reason=referral.cancel_reason,
        patient=patient(db, referral.patient_id) if view == ReferralView.FULL else None,
        doctor=provider(db, referral.doctor_id),
        physiotherapist=provider(db, referral.physiotherapist_id),
        documents=_documents(db, user, referral, view),
        has_plan=has_plan,
        created_at=referral.created_at,
        patient_consented_at=referral.patient_consented_at,
        accepted_at=referral.accepted_at,
        closed_at=referral.closed_at,
    )


def _shown(db: Session, user: User, referral: Referral, view: ReferralView) -> AnyReferral:
    """Render, then audit a non-patient's read of patient data (FULL only: a preview
    holds no patient data)."""
    result = render(db, user, referral, view)
    if view == ReferralView.FULL:
        audit_read(db, user, referral, "referral")
    return result


# --- creating ------------------------------------------------------------------------------


def _ensure_physiotherapist(db: Session, physiotherapist_id: uuid.UUID) -> None:
    """An active, approved physiotherapist with a completed profile (FR-006, ADR-042)."""
    found = db.scalar(
        select(User.id)
        .join(ProviderProfile, ProviderProfile.user_id == User.id)
        .where(
            User.id == physiotherapist_id,
            User.role == Role.PHYSIOTHERAPIST,
            User.account_state == AccountState.ACTIVE,
            ProviderProfile.profile_completed.is_(True),
            ProviderProfile.verification_status == VerificationStatus.APPROVED,
        )
    )
    if found is None:
        raise ApiError(
            422,
            "physiotherapist_not_available",
            "Choose a physiotherapist from the directory.",
        )


def create_referral(
    db: Session, doctor: User, patient_id: uuid.UUID, body: ReferralCreate, request: Request
) -> ReferralOut:
    """The router has checked the relationship and the rehabilitation scope (FR-047)."""
    _ensure_physiotherapist(db, body.physiotherapist_id)
    document_ids = list(dict.fromkeys(body.document_ids))  # drop repeats, keep the order
    if document_ids:
        # Proposing documents shows their titles to the patient's physiotherapist later:
        # the doctor must have the documents scope now (403 and audited otherwise).
        require_access(db, doctor, patient_id, Scope.DOCUMENTS, "read", request)
        owned = set(
            db.scalars(
                select(MedicalDocument.id).where(
                    MedicalDocument.id.in_(document_ids), MedicalDocument.patient_id == patient_id
                )
            )
        )
        if owned != set(document_ids):
            raise ApiError(422, "unknown_document", "Some documents do not belong to this patient.")

    referral = Referral(
        id=uuid.uuid4(),
        patient_id=patient_id,
        doctor_id=doctor.id,
        physiotherapist_id=body.physiotherapist_id,
        reason=body.reason,
        goals=body.goals,
        precautions=body.precautions,
    )
    try:
        with db.begin_nested():
            db.add(referral)
            db.flush()
    except IntegrityError:
        raise ApiError(
            409,
            "referral_already_open",
            "This patient already has an open referral to this physiotherapist.",
        ) from None
    for document_id in document_ids:
        db.add(ReferralDocumentShare(referral_id=referral.id, document_id=document_id))
    audit_referral(db, doctor.id, "referral.created", referral)
    db.commit()
    db.refresh(referral)
    return render(db, doctor, referral, ReferralView.FULL)


# --- reading -------------------------------------------------------------------------------


def list_for_patient(db: Session, user: User, patient_id: uuid.UUID) -> ReferralList:
    """For the patient and for doctors with the rehabilitation scope (checked by the
    router): every referral of the patient, newest first."""
    rows = db.scalars(
        select(Referral)
        .where(Referral.patient_id == patient_id)
        .order_by(Referral.created_at.desc(), Referral.id)
    ).all()
    items = [render(db, user, row, ReferralView.FULL) for row in rows]
    if user.id != patient_id:
        audit_read_patient(db, user, patient_id)
    return ReferralList(items=items)


def audit_read_patient(db: Session, user: User, patient_id: uuid.UUID) -> None:
    """A doctor read the patient's referral list (commits, like audit_read)."""
    audit.record(
        db,
        actor_id=user.id,
        action="record.viewed",
        resource_type="patient",
        resource_id=patient_id,
        details={"section": "referrals"},
    )
    db.commit()


def list_for_physiotherapist(db: Session, physio: User) -> ReferralList:
    """The physiotherapist's referrals, newest first, each at its view. Referrals still
    waiting for the patient's consent are not listed (FR-048)."""
    rows = db.scalars(
        select(Referral)
        .where(
            Referral.physiotherapist_id == physio.id,
            Referral.status != ReferralStatus.AWAITING_PATIENT_CONSENT,
        )
        .order_by(Referral.created_at.desc(), Referral.id)
    ).all()
    items = []
    for row in rows:
        view = referral_view(db, physio, row)
        items.append(render(db, physio, row, view))
        if view == ReferralView.FULL:
            audit_read(db, physio, row, "referral")
    return ReferralList(items=items)


def get_referral(db: Session, user: User, referral_id: uuid.UUID, request: Request) -> AnyReferral:
    referral, view = require_referral(db, user, referral_id, "read", request)
    return _shown(db, user, referral, view)


# --- status changes ------------------------------------------------------------------------


def consent(
    db: Session, user: User, referral_id: uuid.UUID, body: ReferralConsent, request: Request
) -> AnyReferral:
    """The patient consents (FR-048) and keeps some or none of the proposed documents."""
    referral, view = require_referral(db, user, referral_id, "consent", request, lock=True)
    ensure_allowed(referral.status, ReferralStatus.PENDING, "patient")
    shares = db.scalars(
        select(ReferralDocumentShare).where(ReferralDocumentShare.referral_id == referral.id)
    ).all()
    proposed = {share.document_id for share in shares}
    kept = set(body.document_ids)
    if not kept <= proposed:
        raise ApiError(
            422,
            "document_not_proposed",
            "Only documents the doctor proposed can be shared with this referral.",
        )
    now = clock.now()
    for share in shares:
        if share.document_id in kept:
            share.status = ShareStatus.ACTIVE
        else:
            share.status, share.revoked_at = ShareStatus.REVOKED, now
    referral.status = ReferralStatus.PENDING
    referral.patient_consented_at = now
    audit_referral(db, user.id, "referral.consented", referral, documents=str(len(kept)))
    db.commit()
    return render(db, user, referral, view)


def _close(
    db: Session,
    user: User,
    referral_id: uuid.UUID,
    request: Request,
    *,
    action: ReferralAction,
    target: ReferralStatus,
    actor: Actor,
    audit_action: str,
    only_from: ReferralStatus | None = None,
    **reasons: str,
) -> AnyReferral:
    """Move a referral to a final status for a person. `only_from` narrows the transition
    table for one button: the patient's "decline" and "end" are both patient moves to
    cancelled, but decline is only for a referral awaiting consent and end only for an
    accepted one."""
    referral, _ = require_referral(db, user, referral_id, action, request, lock=True)
    if only_from is not None and referral.status != only_from:
        raise refuse(referral.status, target)
    close_referral(db, referral, target, actor, clock.now(), **reasons)
    detail = {"reason": str(reasons["cancel_reason"])} if "cancel_reason" in reasons else {}
    audit_referral(db, user.id, audit_action, referral, **detail)
    db.commit()
    # Show the result at the caller's view after the change (a physiotherapist who
    # rejected now has the preview).
    return render(db, user, referral, referral_view(db, user, referral))


def decline(db: Session, user: User, referral_id: uuid.UUID, request: Request) -> AnyReferral:
    """The patient says no before consenting (FR-048)."""
    return _close(
        db,
        user,
        referral_id,
        request,
        action="consent",
        target=ReferralStatus.CANCELLED,
        actor="patient",
        audit_action="referral.cancelled",
        only_from=ReferralStatus.AWAITING_PATIENT_CONSENT,
        cancel_reason=CancelReason.PATIENT_DECLINED,
    )


def end(db: Session, user: User, referral_id: uuid.UUID, request: Request) -> AnyReferral:
    """FR-056a: the patient ends an accepted referral; no doctor's scope changes."""
    return _close(
        db,
        user,
        referral_id,
        request,
        action="consent",
        target=ReferralStatus.CANCELLED,
        actor="patient",
        audit_action="referral.cancelled",
        only_from=ReferralStatus.ACCEPTED,
        cancel_reason=CancelReason.PATIENT_ENDED,
    )


def cancel(db: Session, user: User, referral_id: uuid.UUID, request: Request) -> AnyReferral:
    """The referring doctor, before acceptance (the transition table allows no later)."""
    return _close(
        db,
        user,
        referral_id,
        request,
        action="cancel",
        target=ReferralStatus.CANCELLED,
        actor="doctor",
        audit_action="referral.cancelled",
        cancel_reason=CancelReason.DOCTOR_CANCELLED,
    )


def reject(
    db: Session, user: User, referral_id: uuid.UUID, body: ReferralReject, request: Request
) -> AnyReferral:
    return _close(
        db,
        user,
        referral_id,
        request,
        action="respond",
        target=ReferralStatus.REJECTED,
        actor="physiotherapist",
        audit_action="referral.rejected",
        rejection_reason=body.reason,
    )


def accept(db: Session, user: User, referral_id: uuid.UUID, request: Request) -> AnyReferral:
    referral, _ = require_referral(db, user, referral_id, "respond", request, lock=True)
    ensure_allowed(referral.status, ReferralStatus.ACCEPTED, "physiotherapist")
    referral.status = ReferralStatus.ACCEPTED
    referral.accepted_at = clock.now()
    audit_referral(db, user.id, "referral.accepted", referral)
    db.commit()
    return _shown(db, user, referral, ReferralView.FULL)


# --- documents shared through the referral ---------------------------------------------------


def download_shared_document(
    db: Session,
    storage: StorageService,
    user: User,
    referral_id: uuid.UUID,
    document_id: uuid.UUID,
    request: Request,
) -> tuple[bytes, dict[str, str]]:
    """The physiotherapist downloads a document the patient shared with this referral,
    only while it is accepted and the share is active (FR-050, FR-056)."""
    referral, _ = require_referral(db, user, referral_id, "download", request)
    document = db.scalar(
        select(MedicalDocument)
        .join(ReferralDocumentShare, ReferralDocumentShare.document_id == MedicalDocument.id)
        .where(
            ReferralDocumentShare.referral_id == referral.id,
            ReferralDocumentShare.document_id == document_id,
            ReferralDocumentShare.status == ShareStatus.ACTIVE,
        )
    )
    if document is None:
        raise deny(
            user,
            "document_not_shared",
            resource_type="referral",
            resource_id=referral.id,
            details={"operation": "download"},
        )
    return file_for_download(db, storage, user, document)
