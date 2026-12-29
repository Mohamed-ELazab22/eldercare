"""Exercise occurrences and the patient's answers (FR-032, FR-053, FR-054; M6 point E).

Exactly the M4 rules for medications (medications/adherence.py), applied to exercises:
- occurrences come from the exercise's schedule versions (scheduling/occurrences.py);
- an answer is accepted from 1 hour before to 24 hours after the occurrence;
- one answer per occurrence, final; the same client_operation_id again replays it;
- Not Recorded is derived, never stored (BR-010).
Added for exercises: pain (0–10) and difficulty (easy / ok / hard) only with Done, and
no answers once the plan is closed.
"""

import uuid
from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import clock
from app.core.access import require_referral
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.medications.occurrence_listing import (
    CLOSES_AFTER,
    MAX_RANGE,
    OPENS_BEFORE,
    status_of,
)
from app.modules.rehab.common import audit_read
from app.modules.rehab.models import (
    Exercise,
    ExerciseAdherenceLog,
    ExerciseResponse,
    ExerciseVersion,
    PlanStatus,
    Referral,
    ReferralStatus,
    RehabPlan,
)
from app.modules.rehab.plans import ensure_plan_open, exercises_of, plan_of
from app.modules.rehab.schemas import (
    ExerciseAnswerCreate,
    ExerciseAnswerOut,
    ExerciseOccurrenceOut,
    MyExerciseOccurrence,
    MyExerciseOccurrences,
    OccurrenceCounts,
    OccurrenceList,
)
from app.modules.scheduling.models import SourceType
from app.modules.scheduling.occurrences import find_occurrence, generate_occurrences
from app.modules.scheduling.versions import patient_timezone, versions_by_source

HIGH_PAIN = 7  # FR-068
MAX_DAYS = 30


def answer_out(log: ExerciseAdherenceLog) -> ExerciseAnswerOut:
    return ExerciseAnswerOut(
        id=log.id,
        exercise_id=log.exercise_id,
        scheduled_at=log.scheduled_at,
        response=log.response,
        pain_level=log.pain_level,
        difficulty=log.difficulty,
        responded_at=log.responded_at,
        client_operation_id=log.client_operation_id,
        schedule_version=log.schedule_version,
    )


# --- answering -----------------------------------------------------------------------------


def _by_operation_id(db: Session, operation_id: uuid.UUID) -> ExerciseAdherenceLog | None:
    return db.scalar(
        select(ExerciseAdherenceLog).where(ExerciseAdherenceLog.client_operation_id == operation_id)
    )


def _replay(log: ExerciseAdherenceLog, patient: User, data: ExerciseAnswerCreate):
    same = (
        log.patient_id == patient.id
        and log.exercise_id == data.exercise_id
        and log.scheduled_at == data.scheduled_at
        and log.response == data.response
        and log.pain_level == data.pain_level
        and log.difficulty == data.difficulty
    )
    if not same:
        raise ApiError(
            409,
            "operation_id_reused",
            "This client_operation_id was already used for a different answer.",
        )
    return answer_out(log)


def _existing(db: Session, exercise_id: uuid.UUID, scheduled_at: datetime):
    return db.scalar(
        select(ExerciseAdherenceLog).where(
            ExerciseAdherenceLog.exercise_id == exercise_id,
            ExerciseAdherenceLog.scheduled_at == scheduled_at,
        )
    )


def _already_answered(existing: ExerciseAdherenceLog) -> ApiError:
    return ApiError(
        409,
        "already_answered",
        "This exercise already has an answer, and an answer cannot be changed.",
        {"existing": answer_out(existing).model_dump(mode="json")},
    )


def record_answer(
    db: Session, patient: User, data: ExerciseAnswerCreate, request: Request
) -> tuple[ExerciseAnswerOut, bool]:
    """Returns the answer and whether it was created now (201) or replayed (200)."""
    previous = _by_operation_id(db, data.client_operation_id)
    if previous is not None:
        return _replay(previous, patient, data), False

    if data.response != ExerciseResponse.COMPLETED and (
        data.pain_level is not None or data.difficulty is not None
    ):
        raise ApiError(
            422,
            "ratings_only_when_done",
            "Pain and difficulty can only be given when the exercise was done.",
        )
    exercise = db.scalar(
        select(Exercise).where(Exercise.id == data.exercise_id, Exercise.patient_id == patient.id)
    )
    if exercise is None:  # someone else's exercise looks exactly like a missing one
        raise ApiError(404, "exercise_not_found", "This exercise was not found.")
    plan = db.get(RehabPlan, exercise.plan_id)
    referral, _ = require_referral(db, patient, plan.referral_id, "answer", request)
    ensure_plan_open(referral, plan)

    versions = versions_by_source(db, SourceType.EXERCISE, [exercise.id])
    occurrence = find_occurrence(versions.get(exercise.id, []), data.scheduled_at)
    if occurrence is None:
        raise ApiError(
            422, "not_an_occurrence", "There is no exercise at this time in the schedule."
        )
    now = clock.now()
    opens_at = occurrence.scheduled_at - OPENS_BEFORE
    closes_at = occurrence.scheduled_at + CLOSES_AFTER
    if not opens_at <= now <= closes_at:
        raise ApiError(
            422,
            "outside_answer_window",
            "An answer is accepted from 1 hour before until 24 hours after the exercise time.",
            {"opens_at": opens_at.isoformat(), "closes_at": closes_at.isoformat()},
        )
    existing = _existing(db, exercise.id, occurrence.scheduled_at)
    if existing is not None:
        raise _already_answered(existing)

    log = ExerciseAdherenceLog(
        exercise_id=exercise.id,
        patient_id=patient.id,
        scheduled_at=occurrence.scheduled_at,
        response=data.response,
        pain_level=data.pain_level,
        difficulty=data.difficulty,
        responded_at=now,
        client_operation_id=data.client_operation_id,
        schedule_version=occurrence.schedule_version,
    )
    try:
        with db.begin_nested():  # a lost race rolls back only this insert
            db.add(log)
    except IntegrityError:
        previous = _by_operation_id(db, data.client_operation_id)
        if previous is not None:
            return _replay(previous, patient, data), False
        raise _already_answered(_existing(db, exercise.id, occurrence.scheduled_at)) from None
    db.commit()
    return answer_out(log), True


# --- listing -------------------------------------------------------------------------------


def list_occurrences(
    db: Session, user: User, referral_id: uuid.UUID, days: int, request: Request
) -> OccurrenceList:
    """The plan's occurrences over the last `days` local calendar days, today included up
    to midnight (so today's later exercises show as due), newest last. Each item shows
    the exercise as it was in that occurrence's version. Counts stay separate: Not
    Recorded is not "missed" (BR-010)."""
    if not 1 <= days <= MAX_DAYS:
        raise ApiError(422, "invalid_period", f"The period must be 1 to {MAX_DAYS} days.")
    referral, _ = require_referral(db, user, referral_id, "read_plan", request)
    plan = plan_of(db, referral)
    timezone = patient_timezone(db, plan.patient_id)
    zone = ZoneInfo(timezone)
    now = clock.now()
    today = now.astimezone(zone).date()
    start = datetime.combine(today - timedelta(days=days - 1), time(0), tzinfo=zone)
    end = datetime.combine(today + timedelta(days=1), time(0), tzinfo=zone)

    exercises = exercises_of(db, plan.id)
    ids = [e.id for e in exercises]
    versions = versions_by_source(db, SourceType.EXERCISE, ids)
    contents: dict[tuple[uuid.UUID, int], ExerciseVersion] = {
        (row.exercise_id, row.version): row
        for row in db.scalars(select(ExerciseVersion).where(ExerciseVersion.exercise_id.in_(ids)))
    }
    answers = {
        (log.exercise_id, log.scheduled_at): log
        for log in db.scalars(
            select(ExerciseAdherenceLog).where(
                ExerciseAdherenceLog.exercise_id.in_(ids),
                ExerciseAdherenceLog.scheduled_at >= start,
                ExerciseAdherenceLog.scheduled_at < end,
            )
        )
    }

    items: list[ExerciseOccurrenceOut] = []
    counts: dict[str, int] = defaultdict(int)
    for exercise in exercises:
        for occurrence in generate_occurrences(versions.get(exercise.id, []), start, end):
            content = contents[(exercise.id, occurrence.schedule_version)]
            log = answers.get((exercise.id, occurrence.scheduled_at))
            status = status_of(occurrence.scheduled_at, log.response if log else None, now)
            counts[status] += 1
            pain = log.pain_level if log else None
            items.append(
                ExerciseOccurrenceOut(
                    exercise_id=exercise.id,
                    scheduled_at=occurrence.scheduled_at,
                    schedule_version=occurrence.schedule_version,
                    name=content.name,
                    sets=content.sets,
                    repetitions=content.repetitions,
                    hold_seconds=content.hold_seconds,
                    notes=content.notes,
                    status=status,
                    opens_at=occurrence.scheduled_at - OPENS_BEFORE,
                    closes_at=occurrence.scheduled_at + CLOSES_AFTER,
                    pain_level=pain,
                    difficulty=log.difficulty if log else None,
                    high_pain=pain is not None and pain >= HIGH_PAIN,
                )
            )
    items.sort(key=lambda item: (item.scheduled_at, item.name))
    result = OccurrenceList(
        period_start=start,
        period_end=end,
        timezone=timezone,
        counts=OccurrenceCounts(**counts),
        items=items,
    )
    audit_read(db, user, referral, "exercise_answers")
    return result


def my_occurrences(
    db: Session, patient: User, start: datetime, end: datetime
) -> MyExerciseOccurrences:
    """The patient's own exercise occurrences in [start, end), at most 31 days (M12,
    ADR-038): every exercise of an active plan of an accepted referral. Used for the
    phone's exercise reminders and the assistant's "coming up" sentence."""
    if end <= start or end - start > MAX_RANGE:
        raise ApiError(
            422,
            "invalid_range",
            "`to` must be after `from`, and the range at most 31 days.",
            {"max_days": MAX_RANGE.days},
        )
    now = clock.now()
    plans = db.execute(
        select(RehabPlan.id, Referral.id)
        .join(Referral, Referral.id == RehabPlan.referral_id)
        .where(
            Referral.patient_id == patient.id,
            Referral.status == ReferralStatus.ACCEPTED,
            RehabPlan.status == PlanStatus.ACTIVE,
        )
    ).all()
    items: list[MyExerciseOccurrence] = []
    for plan_id, referral_id in plans:
        exercises = exercises_of(db, plan_id)
        ids = [e.id for e in exercises]
        versions = versions_by_source(db, SourceType.EXERCISE, ids)
        names = {
            (row.exercise_id, row.version): row.name
            for row in db.scalars(
                select(ExerciseVersion).where(ExerciseVersion.exercise_id.in_(ids))
            )
        }
        answers = {
            (log.exercise_id, log.scheduled_at): log.response
            for log in db.scalars(
                select(ExerciseAdherenceLog).where(
                    ExerciseAdherenceLog.exercise_id.in_(ids),
                    ExerciseAdherenceLog.scheduled_at >= start,
                    ExerciseAdherenceLog.scheduled_at < end,
                )
            )
        }
        for exercise in exercises:
            for occurrence in generate_occurrences(versions.get(exercise.id, []), start, end):
                at = occurrence.scheduled_at
                items.append(
                    MyExerciseOccurrence(
                        exercise_id=exercise.id,
                        referral_id=referral_id,
                        scheduled_at=at,
                        name=names[(exercise.id, occurrence.schedule_version)],
                        status=status_of(at, answers.get((exercise.id, at)), now),
                        opens_at=at - OPENS_BEFORE,
                        closes_at=at + CLOSES_AFTER,
                    )
                )
    items.sort(key=lambda item: (item.scheduled_at, item.name, str(item.exercise_id)))
    return MyExerciseOccurrences(
        items=items, timezone=patient_timezone(db, patient.id), server_time=now
    )
