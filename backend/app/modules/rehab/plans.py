"""Rehabilitation plans and exercises (FR-052, FR-056; BR-004; M6 point D).

Only the referral's physiotherapist changes a plan (require_referral "manage"), and only
while the referral is accepted and the plan active; otherwise 409. An exercise edit
starts a new version (common.next_exercise_version), so past occurrences and answers
keep what was asked of the patient at the time. Exercises are ended, never deleted.
"""

import uuid
from collections.abc import Iterable

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.access import require_referral
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.medications.common import ensure_end_not_past
from app.modules.rehab.common import (
    audit_read,
    audit_referral,
    close_referral,
    end_exercise_versions,
    next_exercise_version,
    start_exercise_versions,
)
from app.modules.rehab.models import (
    Exercise,
    PlanStatus,
    ProgressReport,
    ProgressReportVersion,
    Referral,
    ReferralStatus,
    RehabPlan,
    ReportType,
)
from app.modules.rehab.schemas import (
    ExerciseCreate,
    ExerciseOut,
    ExerciseUpdate,
    PlanComplete,
    PlanCreate,
    PlanOut,
    PlanUpdate,
)
from app.modules.scheduling.schemas import Schedule
from app.modules.scheduling.versions import patient_timezone


def plan_of(db: Session, referral: Referral, lock: bool = False) -> RehabPlan:
    query = select(RehabPlan).where(RehabPlan.referral_id == referral.id)
    if lock:
        query = query.with_for_update()
    plan = db.scalar(query)
    if plan is None:
        raise ApiError(404, "plan_not_found", "This referral has no plan yet.")
    return plan


def ensure_plan_open(referral: Referral, plan: RehabPlan) -> None:
    if referral.status != ReferralStatus.ACCEPTED or plan.status != PlanStatus.ACTIVE:
        raise ApiError(409, "plan_closed", "This plan is closed and can no longer be changed.")


def exercises_of(db: Session, plan_id: uuid.UUID) -> list[Exercise]:
    return list(
        db.scalars(
            select(Exercise)
            .where(Exercise.plan_id == plan_id)
            .order_by(Exercise.is_active.desc(), Exercise.created_at, Exercise.id)
        )
    )


def _exercise_out(exercise: Exercise) -> ExerciseOut:
    return ExerciseOut(
        id=exercise.id,
        name=exercise.name,
        sets=exercise.sets,
        repetitions=exercise.repetitions,
        hold_seconds=exercise.hold_seconds,
        notes=exercise.notes,
        schedule=Schedule.model_validate(exercise.schedule),
        is_active=exercise.is_active,
        version=exercise.version,
        ended_at=exercise.ended_at,
    )


def plan_out(db: Session, plan: RehabPlan) -> PlanOut:
    return PlanOut(
        id=plan.id,
        referral_id=plan.referral_id,
        title=plan.title,
        goals=plan.goals,
        status=plan.status,
        exercises=[_exercise_out(e) for e in exercises_of(db, plan.id)],
        created_at=plan.created_at,
        closed_at=plan.closed_at,
    )


def _add_exercises(
    db: Session, plan: RehabPlan, items: Iterable[ExerciseCreate], timezone: str, now
) -> list[Exercise]:
    added = []
    for item in items:
        ensure_end_not_past(db, plan.patient_id, item.schedule)
        exercise = Exercise(
            id=uuid.uuid4(),
            plan_id=plan.id,
            patient_id=plan.patient_id,
            name=item.name,
            sets=item.sets,
            repetitions=item.repetitions,
            hold_seconds=item.hold_seconds,
            notes=item.notes,
            schedule=item.schedule.stored(),
        )
        db.add(exercise)
        db.flush()
        start_exercise_versions(db, exercise, timezone, now)
        added.append(exercise)
    return added


def _managed(db: Session, user: User, referral_id: uuid.UUID, request: Request):
    """The referral and its plan, locked, for a change by its physiotherapist."""
    referral, _ = require_referral(db, user, referral_id, "manage", request, lock=True)
    plan = plan_of(db, referral, lock=True)
    ensure_plan_open(referral, plan)
    return referral, plan


# --- plan ----------------------------------------------------------------------------------


def create_plan(
    db: Session, user: User, referral_id: uuid.UUID, body: PlanCreate, request: Request
) -> PlanOut:
    """One plan per accepted referral (FR-052)."""
    referral, _ = require_referral(db, user, referral_id, "manage", request, lock=True)
    if referral.status != ReferralStatus.ACCEPTED:
        raise ApiError(409, "referral_not_accepted", "A plan needs an accepted referral.")
    if db.scalar(select(RehabPlan.id).where(RehabPlan.referral_id == referral.id)):
        raise ApiError(409, "plan_exists", "This referral already has a plan.")
    now = clock.now()
    plan = RehabPlan(
        id=uuid.uuid4(),
        referral_id=referral.id,
        patient_id=referral.patient_id,
        physiotherapist_id=referral.physiotherapist_id,
        title=body.title,
        goals=body.goals,
    )
    db.add(plan)
    db.flush()
    _add_exercises(db, plan, body.exercises, patient_timezone(db, plan.patient_id), now)
    audit_referral(db, user.id, "plan.created", referral, plan_id=str(plan.id))
    db.commit()
    return plan_out(db, plan)


def get_plan(db: Session, user: User, referral_id: uuid.UUID, request: Request) -> PlanOut:
    referral, _ = require_referral(db, user, referral_id, "read_plan", request)
    result = plan_out(db, plan_of(db, referral))
    audit_read(db, user, referral, "plan")
    return result


def update_plan(
    db: Session, user: User, referral_id: uuid.UUID, body: PlanUpdate, request: Request
) -> PlanOut:
    referral, plan = _managed(db, user, referral_id, request)
    for field in body.model_fields_set:
        setattr(plan, field, getattr(body, field))
    audit_referral(db, user.id, "plan.updated", referral, plan_id=str(plan.id))
    db.commit()
    return plan_out(db, plan)


def complete_plan(
    db: Session, user: User, referral_id: uuid.UUID, body: PlanComplete, request: Request
) -> PlanOut:
    """Completing the plan completes the referral and revokes its shares (FR-056)."""
    referral, plan = _managed(db, user, referral_id, request)
    now = clock.now()
    if body.final_report is not None:
        report = ProgressReport(
            id=uuid.uuid4(),
            plan_id=plan.id,
            physiotherapist_id=user.id,
            report_type=ReportType.FINAL_REPORT,
        )
        db.add(report)
        db.flush()
        db.add(
            ProgressReportVersion(
                report_id=report.id,
                version=1,
                summary=body.final_report.summary,
                observations=body.final_report.observations,
            )
        )
    close_referral(db, referral, ReferralStatus.COMPLETED, "physiotherapist", now)
    audit_referral(db, user.id, "referral.completed", referral, plan_id=str(plan.id))
    db.commit()
    return plan_out(db, plan)


# --- exercises -----------------------------------------------------------------------------


def add_exercise(
    db: Session, user: User, referral_id: uuid.UUID, body: ExerciseCreate, request: Request
) -> ExerciseOut:
    referral, plan = _managed(db, user, referral_id, request)
    timezone = patient_timezone(db, plan.patient_id)
    [exercise] = _add_exercises(db, plan, [body], timezone, clock.now())
    audit_referral(db, user.id, "exercise.created", referral, exercise_id=str(exercise.id))
    db.commit()
    return _exercise_out(exercise)


def _exercise_in(db: Session, plan: RehabPlan, exercise_id: uuid.UUID) -> Exercise:
    exercise = db.scalar(
        select(Exercise)
        .where(Exercise.id == exercise_id, Exercise.plan_id == plan.id)
        .with_for_update()
    )
    if exercise is None:
        raise ApiError(404, "exercise_not_found", "This exercise was not found in the plan.")
    if not exercise.is_active:
        raise ApiError(409, "exercise_ended", "This exercise has ended and cannot be changed.")
    return exercise


def update_exercise(
    db: Session,
    user: User,
    referral_id: uuid.UUID,
    exercise_id: uuid.UUID,
    body: ExerciseUpdate,
    request: Request,
) -> ExerciseOut:
    """Any change starts a new version (rule 5 of SRS 6.5, applied to the whole exercise).
    A body that changes nothing creates no version."""
    referral, plan = _managed(db, user, referral_id, request)
    exercise = _exercise_in(db, plan, exercise_id)
    changed = False
    for field in body.model_fields_set:
        value = getattr(body, field)
        if field == "schedule":
            ensure_end_not_past(db, plan.patient_id, value)
            value = value.stored()
        if getattr(exercise, field) != value:
            setattr(exercise, field, value)
            changed = True
    if changed:
        timezone = patient_timezone(db, plan.patient_id)
        next_exercise_version(db, exercise, timezone, clock.now())
        audit_referral(db, user.id, "exercise.updated", referral, exercise_id=str(exercise.id))
        db.commit()
    return _exercise_out(exercise)


def end_exercise(
    db: Session, user: User, referral_id: uuid.UUID, exercise_id: uuid.UUID, request: Request
) -> ExerciseOut:
    referral, plan = _managed(db, user, referral_id, request)
    exercise = _exercise_in(db, plan, exercise_id)
    now = clock.now()
    exercise.is_active = False
    exercise.ended_at = now
    end_exercise_versions(db, exercise, now)
    audit_referral(db, user.id, "exercise.ended", referral, exercise_id=str(exercise.id))
    db.commit()
    return _exercise_out(exercise)


# --- time-zone change (SRS 6.5 rule 5) -----------------------------------------------------


def rezone_exercises(db: Session, patient_id: uuid.UUID, timezone: str, now) -> None:
    """Called with the medication rezoning when the patient changes time zone: every
    running exercise continues, unchanged, in the new zone. The caller commits."""
    exercises = db.scalars(
        select(Exercise)
        .join(RehabPlan, RehabPlan.id == Exercise.plan_id)
        .where(
            Exercise.patient_id == patient_id,
            Exercise.is_active.is_(True),
            RehabPlan.status == PlanStatus.ACTIVE,
        )
        .with_for_update(of=Exercise)
    ).all()
    for exercise in exercises:
        next_exercise_version(db, exercise, timezone, now)
