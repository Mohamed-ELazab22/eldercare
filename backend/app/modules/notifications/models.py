"""In-app notifications (FR-069, FR-070; M8).

A notification stores what happened (its type), who caused it and what it points to,
never text. The app writes the sentence in the reader's language from the type and the
actor's name, so a notification cannot hold a diagnosis, a medication name or any other
medical detail by construction (FR-069; deviation from the title/body columns of the
database design, recorded there).
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core import clock
from app.core.database import Base


class NotificationType(StrEnum):
    INVITATION_ACCEPTED = "invitation_accepted"  # to whoever created the invitation
    CONSENT_CHANGED = "consent_changed"  # to the doctor: the patient changed sharing
    RELATIONSHIP_ENDED = "relationship_ended"  # to the other side
    REFERRAL_AWAITING_CONSENT = "referral_awaiting_consent"  # to the patient
    REFERRAL_RECEIVED = "referral_received"  # to the physiotherapist, after consent
    REFERRAL_ACCEPTED = "referral_accepted"  # to the doctor and the patient
    REFERRAL_REJECTED = "referral_rejected"
    REFERRAL_CANCELLED = "referral_cancelled"
    REFERRAL_COMPLETED = "referral_completed"
    REPORT_CREATED = "report_created"  # to the doctor and the patient
    INSTRUCTION_DELIVERED = "instruction_delivered"  # to the recipient
    INSTRUCTION_UPDATED = "instruction_updated"  # a new approved version


class ReferenceType(StrEnum):
    RELATIONSHIP = "relationship"
    REFERRAL = "referral"
    INSTRUCTION = "instruction"


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_id_created_at", "user_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    type: Mapped[str] = mapped_column(String(40))
    # Whose name the app shows ("Dr. Sara accepted the referral"); None when the reader
    # must not learn who it was (see service.notify_referral).
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reference_type: Mapped[str] = mapped_column(String(20))
    reference_id: Mapped[uuid.UUID] = mapped_column()
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # From the app clock (not the database's), so tests can move time.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: clock.now(), server_default=func.now()
    )
