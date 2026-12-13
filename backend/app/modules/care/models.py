"""Care relationship tables (database design section 2): invitations, relationships,
consent records.

A relationship by itself grants nothing (BR-002): a doctor sees a data category only while
the relationship is active AND an active consent row exists for that scope.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.scopes import ALL_SCOPES

_scope_array = "ARRAY[" + ", ".join(f"'{s}'" for s in ALL_SCOPES) + "]::varchar[]"
_scope_list = ", ".join(f"'{s}'" for s in ALL_SCOPES)


class InvitationStatus:
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class RelationshipStatus:
    ACTIVE = "active"
    TERMINATED = "terminated"


class ConnectionInvitation(Base):
    __tablename__ = "connection_invitations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'expired', 'cancelled')",
            name="status",
        ),
        # Only the four scopes may be proposed (the <@ operator means "is contained in").
        CheckConstraint(
            f"proposed_scopes IS NULL OR proposed_scopes <@ {_scope_array}",
            name="proposed_scopes_known",
        ),
        CheckConstraint(
            "(status = 'accepted') = (accepted_by_id IS NOT NULL)",
            name="accepted_by_matches_status",
        ),
        CheckConstraint("code ~ '^[A-Z2-9]{8}$'", name="code_format"),
        Index("ix_connection_invitations_initiator_id_status", "initiator_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    initiator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # Stored without the dash, upper case: "ABCD-EFGH" is stored as "ABCDEFGH".
    code: Mapped[str] = mapped_column(String(8), unique=True)
    # Only patient invitations carry scopes (FR-013); applied when a doctor accepts.
    proposed_scopes: Mapped[list[str] | None] = mapped_column(ARRAY(String(20)))
    status: Mapped[str] = mapped_column(
        String(20), default=InvitationStatus.PENDING, server_default=InvitationStatus.PENDING
    )
    accepted_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CareRelationship(Base):
    __tablename__ = "care_relationships"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'terminated')", name="status"),
        CheckConstraint("patient_id <> doctor_id", name="different_users"),
        # terminated_at and terminated_by_id are set exactly when the relationship ends.
        CheckConstraint(
            "(status = 'terminated') = (terminated_at IS NOT NULL)"
            " AND (status = 'terminated') = (terminated_by_id IS NOT NULL)",
            name="termination_matches_status",
        ),
        # At most one ACTIVE relationship per pair; ended ones stay as history, so the
        # pair can link again later (M2 decision 6).
        Index(
            "uq_care_relationships_active_pair",
            "patient_id",
            "doctor_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_care_relationships_doctor_id_status", "doctor_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(
        String(20), default=RelationshipStatus.ACTIVE, server_default=RelationshipStatus.ACTIVE
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    terminated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    terminated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    @property
    def is_active(self) -> bool:
        return self.status == RelationshipStatus.ACTIVE


class ConsentRecord(Base):
    """One row per grant. Revoking sets revoked_at; granting again adds a new row, so the
    history of every change is kept."""

    __tablename__ = "consent_records"
    __table_args__ = (
        CheckConstraint(f"scope IN ({_scope_list})", name="scope"),
        CheckConstraint("revoked_at IS NULL OR revoked_at >= granted_at", name="revoked_after"),
        # At most one ACTIVE grant per relationship and scope.
        Index(
            "uq_consent_records_active_scope",
            "relationship_id",
            "scope",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    relationship_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("care_relationships.id"))
    scope: Mapped[str] = mapped_column(String(20))
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
