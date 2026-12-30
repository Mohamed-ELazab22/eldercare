"""Daily mind exercise logic (M13, ADR-039).

- The patient saves one result per game per local day. Only today: a past day stays no
  data, and a second play on the same day changes nothing.
- The doctor (`medical_records` scope) gets the weekly trend through the Patient
  progress screen (dashboard/progress.py), computed here.
"""

import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.dashboard.schemas import WeekMind
from app.modules.medications.common import patient_today
from app.modules.mind.models import COUNTED, GAME_ITEMS, Game, MindExerciseResult
from app.modules.mind.schemas import ResultSave, TodayOut

# A week with fewer days played shows its days but no share-correct point (decision D7),
# so one bad day never looks like a decline.
MIN_DAYS_FOR_SHARE = 3


def _done_games(db: Session, patient_id: uuid.UUID, day: date) -> list[Game]:
    return [
        Game(g)
        for g in db.scalars(
            select(MindExerciseResult.game).where(
                MindExerciseResult.patient_id == patient_id,
                MindExerciseResult.local_date == day,
            )
        )
    ]


def today(db: Session, patient: User) -> TodayOut:
    day = patient_today(db, patient.id)
    return TodayOut(date=day, done_games=_done_games(db, patient.id, day))


def _check(body: ResultSave) -> None:
    items = GAME_ITEMS[body.game]
    if body.game in COUNTED:
        if body.correct is None or body.correct > items:
            raise ApiError(
                422,
                "invalid_mind_result",
                f"This game needs how many were right, from 0 to {items}.",
            )
    elif body.correct is not None:
        raise ApiError(422, "invalid_mind_result", "This game is practice only: no count.")


def save(db: Session, patient: User, body: ResultSave) -> tuple[TodayOut, bool]:
    """Save today's result for one game. Returns (today, created): False when the game
    was already done today, in which case nothing changes."""
    _check(body)
    day = patient_today(db, patient.id)
    existing = db.scalar(
        select(MindExerciseResult.id).where(
            MindExerciseResult.patient_id == patient.id,
            MindExerciseResult.local_date == day,
            MindExerciseResult.game == body.game,
        )
    )
    created = existing is None
    if created:
        row = MindExerciseResult(
            patient_id=patient.id,
            local_date=day,
            game=body.game,
            items=GAME_ITEMS[body.game],
            correct=body.correct,
        )
        db.add(row)
        db.flush()
        audit.record(
            db,
            actor_id=patient.id,
            action="mind_exercise.saved",
            resource_type="mind_exercise_result",
            resource_id=row.id,
        )
        db.commit()
    return TodayOut(date=day, done_games=_done_games(db, patient.id, day)), created


def weekly_trend(db: Session, patient_id: uuid.UUID, first: date, weeks: int) -> list[WeekMind]:
    """`weeks` weeks of 7 local days from `first`: days played and, when at least
    MIN_DAYS_FOR_SHARE days were played, the share right in the counted games."""
    rows = db.execute(
        select(
            MindExerciseResult.local_date,
            MindExerciseResult.game,
            MindExerciseResult.items,
            MindExerciseResult.correct,
        ).where(
            MindExerciseResult.patient_id == patient_id,
            MindExerciseResult.local_date >= first,
            MindExerciseResult.local_date < first + timedelta(days=7 * weeks),
        )
    ).all()
    days: list[set[date]] = [set() for _ in range(weeks)]
    items = [0] * weeks
    correct = [0] * weeks
    for local_date, game, n_items, n_correct in rows:
        week = (local_date - first).days // 7
        days[week].add(local_date)
        if game in COUNTED and n_correct is not None:
            items[week] += n_items
            correct[week] += n_correct
    result = []
    for index in range(weeks):
        week_start = first + timedelta(days=7 * index)
        share = None
        if len(days[index]) >= MIN_DAYS_FOR_SHARE and items[index]:
            share = round(100 * correct[index] / items[index])
        result.append(
            WeekMind(
                week_start=week_start,
                week_end=week_start + timedelta(days=6),
                days_played=len(days[index]),
                correct_percent=share,
            )
        )
    return result
