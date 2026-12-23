"""Helpers shared by the referral, plan, answer and report services.

- close_referral(): the ONE way a referral reaches a final status. It checks the
  transition table, revokes the referral's document shares, closes the plan and ends
  the exercises' current versions, all in the caller's transaction (FR-056).
- Exercise versioning: an exercise has two version tables with the same numbers,
  exercise_versions (what it says) and schedule_versions (when it is due). The helpers
  below always write both together, so they cannot disagree (M6 point D).
- Audit rows name what happened and to whom, never exercise names, pain or report text.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import audit
from app.modules.auth.models import User
from app.modules.care.schemas import age_on
from app.modules.notifications import service as notifications
from app.modules.profiles.models import PatientProfile, ProviderProfile
from app.modules.rehab.models import (
    Exercise,
    ExerciseVersion,
    PlanStatus,
    Referral,
    ReferralDocumentShare,
    ReferralStatus,
    RehabPlan,
    ShareStatus,
)
from app.modules.rehab.schemas import PatientOut, PersonOut
from app.modules.rehab.transitions import Actor, ensure_allowed
from app.modules.scheduling.models import SourceType
from app.modules.scheduling.schemas import Schedule
from app.modules.scheduling.versions import close_version, replace_version, start_first_version

# --- people ------------------------------------------------------------------------------


def provider(db: Session, user_id: uuid.UUID) -> PersonOut:
    profile = db.get(ProviderProfile, user_id)
    return PersonOut(user_id=user_id, full_name=profile.full_name)


def patient(db: Session, patient_id: uuid.UUID) -> PatientOut:
    profile = db.get(PatientProfile, patient_id)
    return PatientOut(
        user_id=patient_id,
        full_name=profile.full_name,
        age=age_on(profile.date_of_birth, datetime.now(UTC).date()),
    )


# --- audit -------------------------------------------------------------------------------


def audit_read(db: Session, user: User, referral: Referral, section: str) -> None:
    """A doctor or physiotherapist read rehabilitation data of a patient (BR-015 as
    extended). Commits here, so if the audit row cannot be saved no data is returned.
    The patient's own reads are not logged."""
    if user.id == referral.patient_id:
        return
    audit.record(
        db,
        actor_id=user.id,
        action="record.viewed",
        resource_type="referral",
        resource_id=referral.id,
        details={"patient_id": str(referral.patient_id), "section": section},
    )
    db.commit()


def audit_referral(
    db: Session, actor_id: uuid.UUID, action: str, referral: Referral, **details: str
) -> None:
    """Add the audit row of a change, and the notifications it causes (M8); the caller
    commits them with the change."""
    audit.record(
        db,
        actor_id=actor_id,
        action=action,
        resource_type="referral",
        resource_id=referral.id,
        details={"patient_id": str(referral.patient_id), **details},
    )
    notifications.notify_referral(db, action, referral, actor_id)


# --- exercise versions -------------------------------------------------------------------


def _open_exercise_version(db: Session, exercise_id: uuid.UUID) -> ExerciseVersion | None:
    return db.scalar(
        select(ExerciseVersion).where(
            ExerciseVersion.exercise_id == exercise_id, ExerciseVersion.effective_to.is_(None)
        )
    )


def _content_version(exercise: Exercise, number: int, now: datetime) -> ExerciseVersion:
    return ExerciseVersion(
        exercise_id=exercise.id,
        version=number,
        name=exercise.name,
        sets=exercise.sets,
        repetitions=exercise.repetitions,
        hold_seconds=exercise.hold_seconds,
        notes=exercise.notes,
        effective_from=now,
    )


def start_exercise_versions(db: Session, exercise: Exercise, timezone: str, now: datetime) -> None:
    """Version 1 of a new exercise (it must already be flushed, so it has an id)."""
    schedule = Schedule.model_validate(exercise.schedule)
    start_first_version(db, SourceType.EXERCISE, exercise.id, schedule, timezone, now)
    db.add(_content_version(exercise, 1, now))
    exercise.version = 1


def next_exercise_version(db: Session, exercise: Exercise, timezone: str, now: datetime) -> None:
    """End the current version now and start the next one from the exercise's current
    fields. The caller holds a lock on the plan, so two edits cannot interleave."""
    schedule = Schedule.model_validate(exercise.schedule)
    number = replace_version(db, SourceType.EXERCISE, exercise.id, schedule, timezone, now)
    current = _open_exercise_version(db, exercise.id)
    current.effective_to = now
    db.flush()  # close the old content version before opening the new one
    db.add(_content_version(exercise, number, now))
    exercise.version = number


def end_exercise_versions(db: Session, exercise: Exercise, now: datetime) -> None:
    """No occurrences after `now`; answers already given stay."""
    close_version(db, SourceType.EXERCISE, exercise.id, now)
    current = _open_exercise_version(db, exercise.id)
    if current is not None:
        current.effective_to = now


# --- closing a referral ------------------------------------------------------------------


def close_referral(
    db: Session,
    referral: Referral,
    target: ReferralStatus,
    actor: Actor,
    now: datetime,
    *,
    cancel_reason: str | None = None,
    rejection_reason: str | None = None,
) -> None:
    """Move the referral to a final status with all its effects (FR-056). The caller
    holds a lock on the referral and commits."""
    ensure_allowed(referral.status, target, actor)
    referral.status = target
    referral.cancel_reason = cancel_reason
    referral.rejection_reason = rejection_reason
    referral.closed_at = now

    db.execute(
        update(ReferralDocumentShare)
        .where(
            ReferralDocumentShare.referral_id == referral.id,
            ReferralDocumentShare.status != ShareStatus.REVOKED,
        )
        .values(status=ShareStatus.REVOKED, revoked_at=now)
    )

    plan = db.scalar(
        select(RehabPlan).where(RehabPlan.referral_id == referral.id).with_for_update()
    )
    if plan is not None and plan.status == PlanStatus.ACTIVE:
        completed = target == ReferralStatus.COMPLETED
        plan.status = PlanStatus.COMPLETED if completed else PlanStatus.CANCELLED
        plan.closed_at = now
        for exercise in db.scalars(
            select(Exercise).where(Exercise.plan_id == plan.id, Exercise.is_active.is_(True))
        ):
            end_exercise_versions(db, exercise, now)
