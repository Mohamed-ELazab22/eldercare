"""Daily mind exercise results (M13, ADR-039).

The minimum needed for the doctor's weekly trend: one row per patient, local day and
game. Nothing about what was shown or answered is stored (no words, amounts, answers,
timings or tries). A day without a row is no data, never zero.

These are simple games of our own, not a cognitive test: the trend is engagement data
for the doctor only, never shown to the patient.
"""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Game(StrEnum):
    SHOPPING_LIST = "shopping_list"  # remember 4 market items, pick them from 8
    PAIRS = "pairs"  # match 4 pairs of cards
    MONEY = "money"  # 3 simple sums with Egyptian pounds
    CALENDAR = "calendar"  # name today's day and date


# How many items each game has (decision D2). The app sends only how many were right.
GAME_ITEMS = {Game.SHOPPING_LIST: 4, Game.PAIRS: 4, Game.MONEY: 3, Game.CALENDAR: 2}

# The games that count toward the doctor's share-correct line. Pairs and the calendar are
# practice only (decision D3): their `correct` stays empty.
COUNTED = frozenset({Game.SHOPPING_LIST, Game.MONEY})


class MindExerciseResult(Base):
    __tablename__ = "mind_exercise_results"
    __table_args__ = (
        UniqueConstraint("patient_id", "local_date", "game", name="uq_mind_results_day_game"),
        CheckConstraint("game IN ('shopping_list', 'pairs', 'money', 'calendar')", name="game"),
        CheckConstraint("items BETWEEN 1 AND 10", name="items_range"),
        CheckConstraint("correct IS NULL OR correct BETWEEN 0 AND items", name="correct_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    local_date: Mapped[date] = mapped_column(Date)  # the patient's own day (their time zone)
    game: Mapped[str] = mapped_column(String(20))
    items: Mapped[int] = mapped_column(SmallInteger)
    correct: Mapped[int | None] = mapped_column(SmallInteger)  # empty for practice games
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
