"""Food check-in tables (M11, ADR-037).

The log is the patient's own data. A doctor reads it only with an active relationship
and the `medications` scope (FR-014). No interaction result is stored: the doctor's view
is computed when it is read, so the log never holds a claim about safety.
"""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

OTHER_TEXT_MAX = 100


class AlcoholAnswer(StrEnum):
    YES = "yes"
    NO = "no"
    PREFER_NOT = "prefer_not"  # the patient skipped the question


class FoodCheckin(Base):
    """One answered day. A day without a row is Not Recorded (derived, never stored).

    `alcohol` copies the patient's one-time alcohol answer at the moment of saving, so
    an old day keeps what was true then. `other_text` is the short optional text of the
    "Something else" chip; it is shown to the doctor as written and sent nowhere else."""

    __tablename__ = "food_checkins"
    __table_args__ = (
        UniqueConstraint("patient_id", "local_date", name="uq_food_checkins_patient_day"),
        CheckConstraint(
            "alcohol IS NULL OR alcohol IN ('yes', 'no', 'prefer_not')", name="alcohol"
        ),
        CheckConstraint("NOT (none_of_these AND other_text IS NOT NULL)", name="none_no_text"),
        CheckConstraint(f"char_length(other_text) <= {OTHER_TEXT_MAX}", name="other_text_length"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    local_date: Mapped[date] = mapped_column(Date)
    none_of_these: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    other_text: Mapped[str | None] = mapped_column(String(OTHER_TEXT_MAX))
    alcohol: Mapped[str | None] = mapped_column(String(10))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    answered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class FoodCheckinItem(Base):
    """One chip chosen on that day (keys from data/food_chips.csv)."""

    __tablename__ = "food_checkin_items"

    checkin_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("food_checkins.id", ondelete="CASCADE"), primary_key=True
    )
    chip_key: Mapped[str] = mapped_column(String(30), primary_key=True)


class FoodSettings(Base):
    """The patient's one-time, optional alcohol answer (Mohamed, 2026-12-29): asked once,
    skippable, changeable later in the check-in settings. No row means never asked."""

    __tablename__ = "food_settings"
    __table_args__ = (CheckConstraint("alcohol IN ('yes', 'no', 'prefer_not')", name="alcohol"),)

    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    alcohol: Mapped[str] = mapped_column(String(10))
    answered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
