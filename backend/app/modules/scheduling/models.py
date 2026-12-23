"""Schedule versions (SRS 6.5 rules 1 and 5; database design section 4).

A medication or reminder stores only its current schedule. Every schedule it has ever had
is kept here with the time interval in which it applied: `effective_from` (inclusive) to
`effective_to` (exclusive; NULL while current). Occurrences are generated from these rows,
so editing a schedule today never changes what was due yesterday.

Rows are added and closed (effective_to set), never rewritten or deleted.
`source_id` has no foreign key because it points to different tables (doctor_medications,
personal_reminders, exercises). The service writes versions in the same
transaction as the record they belong to.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class SourceType(StrEnum):
    DOCTOR_MEDICATION = "doctor_medication"
    PERSONAL_REMINDER = "personal_reminder"
    EXERCISE = "exercise"  # M6


class ScheduleVersion(Base):
    __tablename__ = "schedule_versions"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('doctor_medication', 'personal_reminder', 'exercise')",
            name="source_type",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from", name="interval_order"
        ),
        UniqueConstraint("source_type", "source_id", "version", name="uq_schedule_versions_source"),
        # At most one open (current) version per record.
        Index(
            "uq_schedule_versions_one_open",
            "source_type",
            "source_id",
            unique=True,
            postgresql_where="effective_to IS NULL",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source_type: Mapped[str] = mapped_column(String(20))
    source_id: Mapped[uuid.UUID] = mapped_column()
    version: Mapped[int] = mapped_column(Integer)
    schedule: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # The patient's IANA time zone when this version started (profile field).
    timezone: Mapped[str] = mapped_column(String(64))
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
