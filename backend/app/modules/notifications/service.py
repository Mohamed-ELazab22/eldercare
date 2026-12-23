"""Creating and reading in-app notifications (FR-069, FR-070; M8).

Other services call the notify_* functions below inside their own transaction, so a
notification is saved exactly when the change it describes is saved, and not at all if
that change is rolled back. Nothing here commits except the read / unread endpoints.

What the app may show is the type and the actor's name. The rules for who learns a name:
- a physiotherapist does not learn who the patient is before accepting a referral
  (Limited Referral Preview, FR-049), so the actor is dropped when the patient (or
  anything the patient did) caused a notification about a referral not yet accepted;
- nobody is notified about their own action.
"""

import uuid
from collections.abc import Iterable

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import clock
from app.modules.notifications.models import Notification, NotificationType, ReferenceType
from app.modules.notifications.schemas import NotificationList, NotificationOut, UnreadCount
from app.modules.profiles.models import PatientProfile, ProviderProfile
from app.modules.rehab.models import Referral

PAGE_SIZE = 50


def _add(
    db: Session,
    recipients: Iterable[uuid.UUID | None],
    kind: NotificationType,
    reference_type: ReferenceType,
    reference_id: uuid.UUID,
    actor_id: uuid.UUID | None,
) -> None:
    for user_id in dict.fromkeys(recipients):  # once each, in order
        if user_id is None or user_id == actor_id:
            continue
        db.add(
            Notification(
                user_id=user_id,
                type=kind,
                actor_id=actor_id,
                reference_type=reference_type,
                reference_id=reference_id,
            )
        )


# --- care relationships (M2) ---------------------------------------------------------------


def notify_invitation_accepted(
    db: Session, initiator_id: uuid.UUID, accepter_id: uuid.UUID, relationship_id: uuid.UUID
) -> None:
    _add(
        db,
        [initiator_id],
        NotificationType.INVITATION_ACCEPTED,
        ReferenceType.RELATIONSHIP,
        relationship_id,
        accepter_id,
    )


def notify_consent_changed(db: Session, relationship) -> None:
    """The patient changed what the doctor may see (which scopes is not stored here)."""
    _add(
        db,
        [relationship.doctor_id],
        NotificationType.CONSENT_CHANGED,
        ReferenceType.RELATIONSHIP,
        relationship.id,
        relationship.patient_id,
    )


def notify_relationship_ended(db: Session, relationship, actor_id: uuid.UUID) -> None:
    _add(
        db,
        [relationship.patient_id, relationship.doctor_id],
        NotificationType.RELATIONSHIP_ENDED,
        ReferenceType.RELATIONSHIP,
        relationship.id,
        actor_id,
    )


# --- referrals and reports (M6) --------------------------------------------------------------

# Referral audit action -> (notification type, who is told).
_REFERRAL_EVENTS: dict[str, tuple[NotificationType, tuple[str, ...]]] = {
    "referral.created": (NotificationType.REFERRAL_AWAITING_CONSENT, ("patient",)),
    "referral.consented": (NotificationType.REFERRAL_RECEIVED, ("physiotherapist",)),
    "referral.accepted": (NotificationType.REFERRAL_ACCEPTED, ("doctor", "patient")),
    "referral.rejected": (NotificationType.REFERRAL_REJECTED, ("doctor", "patient")),
    "referral.cancelled": (
        NotificationType.REFERRAL_CANCELLED,
        ("doctor", "patient", "physiotherapist"),
    ),
    "referral.completed": (NotificationType.REFERRAL_COMPLETED, ("doctor", "patient")),
    "report.created": (NotificationType.REPORT_CREATED, ("doctor", "patient")),
}


def notify_referral(db: Session, action: str, referral, actor_id: uuid.UUID) -> None:
    """Called with every referral audit action; only the ones in _REFERRAL_EVENTS notify."""
    event = _REFERRAL_EVENTS.get(action)
    if event is None:
        return
    kind, roles = event
    people = {
        "doctor": referral.doctor_id,
        "patient": referral.patient_id,
        "physiotherapist": referral.physiotherapist_id,
    }
    for role in roles:
        recipient = people[role]
        shown_actor: uuid.UUID | None = actor_id
        if role == "physiotherapist":
            if referral.patient_consented_at is None:
                continue  # the physiotherapist never saw this referral (FR-048)
            if action == "referral.consented":
                shown_actor = referral.doctor_id  # "New referral from Dr. ..."
            elif referral.accepted_at is None and actor_id != referral.doctor_id:
                shown_actor = None  # would name the patient before acceptance (FR-049)
        if recipient != actor_id:
            _add(db, [recipient], kind, ReferenceType.REFERRAL, referral.id, shown_actor)


# --- instructions (M7) -----------------------------------------------------------------------


def notify_instruction(db: Session, instruction, *, updated: bool) -> None:
    """An approved version reached its recipient. A physiotherapist's notification points
    to the referral, where they read instructions; a patient's to the instruction."""
    kind = (
        NotificationType.INSTRUCTION_UPDATED if updated else NotificationType.INSTRUCTION_DELIVERED
    )
    if instruction.recipient_role == "physiotherapist":
        referral = db.get(Referral, instruction.referral_id)
        _add(
            db,
            [referral.physiotherapist_id],
            kind,
            ReferenceType.REFERRAL,
            referral.id,
            instruction.doctor_id,
        )
    else:
        _add(
            db,
            [instruction.patient_id],
            kind,
            ReferenceType.INSTRUCTION,
            instruction.id,
            instruction.doctor_id,
        )


# --- reading -------------------------------------------------------------------------------


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    names = dict(
        db.execute(
            select(ProviderProfile.user_id, ProviderProfile.full_name).where(
                ProviderProfile.user_id.in_(ids)
            )
        ).all()
    )
    names.update(
        db.execute(
            select(PatientProfile.user_id, PatientProfile.full_name).where(
                PatientProfile.user_id.in_(ids)
            )
        ).all()
    )
    return names


def out(row: Notification, names: dict[uuid.UUID, str]) -> NotificationOut:
    return NotificationOut(
        id=row.id,
        type=row.type,
        actor_name=names.get(row.actor_id) if row.actor_id else None,
        reference_type=row.reference_type,
        reference_id=row.reference_id,
        is_read=row.is_read,
        read_at=row.read_at,
        created_at=row.created_at,
    )


def unread_count(db: Session, user_id: uuid.UUID) -> UnreadCount:
    count = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
    )
    return UnreadCount(unread_count=count or 0)


def list_mine(db: Session, user_id: uuid.UUID, unread_only: bool) -> NotificationList:
    """The newest PAGE_SIZE notifications of the caller, newest first."""
    query = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        query = query.where(Notification.is_read.is_(False))
    rows = db.scalars(
        query.order_by(Notification.created_at.desc(), Notification.id).limit(PAGE_SIZE)
    ).all()
    names = _names(db, {row.actor_id for row in rows if row.actor_id})
    return NotificationList(
        items=[out(row, names) for row in rows],
        unread_count=unread_count(db, user_id).unread_count,
    )


def set_read(db: Session, row: Notification, is_read: bool) -> NotificationOut:
    row.is_read = is_read
    row.read_at = clock.now() if is_read else None
    db.commit()
    names = _names(db, {row.actor_id} if row.actor_id else set())
    return out(row, names)


def read_all(db: Session, user_id: uuid.UUID) -> UnreadCount:
    db.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
        .values(is_read=True, read_at=clock.now())
    )
    db.commit()
    return UnreadCount(unread_count=0)
