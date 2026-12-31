"""Identity tables (database design section 1): users and refresh_tokens."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

# The consent text shown at sign-up (M16, ADR-041). A new text gets a new version, and
# everyone is asked again at their next sign-in.
CONSENT_VERSION = "2026-12-31"


class AccountState:
    ACTIVE = "active"
    DEACTIVATED = "deactivated"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('patient', 'doctor', 'physiotherapist')", name="role"),
        CheckConstraint("account_state IN ('active', 'deactivated')", name="account_state"),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        # deactivated_at is set exactly when the account is deactivated.
        CheckConstraint(
            "(account_state = 'deactivated') = (deactivated_at IS NOT NULL)",
            name="deactivated_at_matches_state",
        ),
        # M16 (ADR-041): the consent time and text version are stored together.
        CheckConstraint(
            "(health_data_consent_at IS NULL) = (health_data_consent_version IS NULL)",
            name="consent_fields_together",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    # Set once at registration; no endpoint changes it (FR-004).
    role: Mapped[str] = mapped_column(String(20))
    account_state: Mapped[str] = mapped_column(
        String(20), default=AccountState.ACTIVE, server_default=AccountState.ACTIVE
    )
    # Every access token carries this number; incrementing it invalidates all of them.
    token_version: Mapped[int] = mapped_column(default=1, server_default="1")
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # M16 (ADR-041): when the person agreed that their health data is stored, and which
    # consent text they saw. Empty for accounts made before M16 until they agree.
    health_data_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    health_data_consent_version: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @property
    def is_active(self) -> bool:
        return self.account_state == AccountState.ACTIVE

    @property
    def consent_needed(self) -> bool:
        """True until the person has agreed to the current consent text."""
        return self.health_data_consent_version != CONSENT_VERSION


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # SHA-256 hex of the token; the token itself is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when the token was rotated: points to the token that replaced it. A revoked token
    # with a successor that is used again signals theft (reuse detection).
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("refresh_tokens.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
