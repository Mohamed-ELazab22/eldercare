"""Audit log (FR-018, NFR-004; database design section 2).

Rows are append-only: a database trigger (migration 0003) rejects UPDATE and DELETE.
Metadata never holds medical content, IP addresses or anything a user typed.
"""

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.database import Base, get_session_factory


class Outcome:
    SUCCESS = "success"
    DENIED = "denied"
    ERROR = "error"


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint("outcome IN ('success', 'denied', 'error')", name="outcome"),
        Index("ix_audit_logs_created_at", "created_at"),
        Index("ix_audit_logs_actor_id_created_at", "actor_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # No foreign key on purpose: audit rows must outlive anything they mention, and denial
    # rows are written from their own session (see record_independently below), which
    # must not wait for user rows that the request has not committed.
    actor_id: Mapped[uuid.UUID | None] = mapped_column()
    action: Mapped[str] = mapped_column(String(60))
    resource_type: Mapped[str] = mapped_column(String(40))
    resource_id: Mapped[uuid.UUID | None] = mapped_column()
    outcome: Mapped[str] = mapped_column(String(10))
    # "metadata" is a reserved attribute name in SQLAlchemy models, so the Python
    # attribute is called details; the database column is still named metadata.
    details: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, default=dict, server_default="{}"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# Only these metadata keys are accepted, and only short plain values: this keeps medical
# content, IP addresses and free text a user typed out of the audit log by construction.
ALLOWED_DETAIL_KEYS = frozenset(
    {
        "reason",  # machine code such as "scope_not_granted"
        "method",  # HTTP method of a denied request
        "route",  # route template, e.g. "/api/v1/patients/{patient_id}/profile"
        "operation",  # "read" or "write"
        "scope",
        "scopes",  # scopes granted at acceptance
        "scopes_granted",
        "scopes_revoked",
        "relationship_id",
        "invitation_id",
        "counterpart_role",  # role of the other party, e.g. "doctor"
        "consent_version",  # version of the sign-up consent text (M16)
        "patient_id",  # whose record was changed, downloaded or refused
        "section",  # which part of the records was read, e.g. "vital_signs"
        "via",  # what triggered the event, e.g. "account_deactivation"
        # M6: ids and counts only, never exercise names, pain ratings or report text
        "plan_id",
        "exercise_id",
        "report_id",
        "version",  # report or instruction version number
        "recipient",  # who an instruction is addressed to: patient or physiotherapist
        "documents",  # how many documents the patient shared with a referral
        # M10-E (ADR-036): doctor-confirmed ingredients, as ids only, and their origin
        "ingredient_ids",
        "origin",  # "ai_suggestion" or "doctor_selected"
    }
)
_MAX_TEXT = 120


def _checked(details: dict[str, Any] | None) -> dict[str, Any]:
    details = details or {}
    unknown = set(details) - ALLOWED_DETAIL_KEYS
    if unknown:
        raise ValueError(f"Audit metadata keys not allowed: {sorted(unknown)}")
    for key, value in details.items():
        items = value if isinstance(value, list) else [value]
        for item in items:
            if not isinstance(item, str) or len(item) > _MAX_TEXT:
                raise ValueError(f"Audit metadata value for {key!r} must be short text")
    return details


def record(
    db: Session,
    *,
    actor_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: uuid.UUID | None = None,
    outcome: str = Outcome.SUCCESS,
    details: dict[str, Any] | None = None,
) -> None:
    """Add an audit row to the given session. Use this for successful events, so the row is
    committed together with the change it describes (or not at all)."""
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            details=_checked(details),
        )
    )


def _new_independent_session() -> Session:
    return get_session_factory()()


# Tests replace this with a session on a separate connection that is rolled back after
# each test (see tests/conftest.py), so ordinary tests leave no audit rows behind.
independent_session_factory: Callable[[], Session] = _new_independent_session


@contextmanager
def independent_session() -> Iterator[Session]:
    """A short-lived session with its own transaction and its own commit.

    Use it for "write, then fail" cases: the request is about to end with an error, so
    the request's session will be rolled back (it is never committed on an error), but
    this write must be kept, e.g. the audit row of an access denial.
    """
    session = independent_session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def record_independently(**kwargs: Any) -> None:
    """Write one audit row in its own transaction (same arguments as record())."""
    with independent_session() as session:
        record(session, **kwargs)
