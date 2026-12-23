"""Home dashboards for the doctor and the physiotherapist (FR-067, FR-068; ADR-031).

Doctor, for each patient who shares the `medications` scope with them now:
- low adherence: under 70% of answered doses taken over the last 7 local days (today
  included). Not Recorded doses are not answered and are not counted (BR-010); a
  patient with no answered dose is not listed;
- unanswered doses today: doses of the patient's local today whose time has passed and
  that have no answer yet (they become Not Recorded only after 24 hours).
The doctor sees the doses the adherence summary shows them: doctor medications and the
reminders the patient shares (FR-030).

Physiotherapist, for each referral accepted by them:
- high pain: answers with pain 7 or above (FR-068) given in the last 7 days;
- no answers for 3 days: an active plan whose exercises have been scheduled for at least
  72 hours, that had occurrences in the last 72 hours and no answer recorded in that time.

Every patient or referral that appears in a list is audited as read (section
"dashboard"), like the screens the lists stand in for.
"""

import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.access import has_active_consent
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.care.models import CareRelationship, RelationshipStatus
from app.modules.dashboard.schemas import (
    DoctorDashboard,
    HighPainAnswer,
    LowAdherencePatient,
    PhysiotherapistDashboard,
    QuietPlan,
    UnansweredPatient,
)
from app.modules.medications.occurrence_listing import list_occurrences
from app.modules.profiles.models import PatientProfile
from app.modules.rehab.answers import HIGH_PAIN
from app.modules.rehab.common import audit_read
from app.modules.rehab.models import (
    Exercise,
    ExerciseAdherenceLog,
    PlanStatus,
    Referral,
    ReferralStatus,
    RehabPlan,
)
from app.modules.scheduling.models import SourceType
from app.modules.scheduling.occurrences import generate_occurrences
from app.modules.scheduling.versions import patient_timezone, versions_by_source

LOW_ADHERENCE_PERCENT = 70
ADHERENCE_DAYS = 7
HIGH_PAIN_WINDOW = timedelta(days=7)
QUIET_WINDOW = timedelta(hours=72)


def taken_percent(taken: int, skipped: int) -> int | None:
    """Share of answered doses that were taken, rounded down, so 69.9% shows as 69 and
    counts as low. None when nothing was answered."""
    answered = taken + skipped
    return None if answered == 0 else (100 * taken) // answered


def _audit_patient(db: Session, user: User, patient_id: uuid.UUID) -> None:
    audit.record(
        db,
        actor_id=user.id,
        action="record.viewed",
        resource_type="patient",
        resource_id=patient_id,
        details={"section": "dashboard"},
    )


def doctor_dashboard(db: Session, doctor: User) -> DoctorDashboard:
    rows = db.execute(
        select(CareRelationship, PatientProfile.full_name)
        .join(PatientProfile, PatientProfile.user_id == CareRelationship.patient_id)
        .where(
            CareRelationship.doctor_id == doctor.id,
            CareRelationship.status == RelationshipStatus.ACTIVE,
        )
        .order_by(PatientProfile.full_name, CareRelationship.patient_id)
    ).all()
    now = clock.now()
    low: list[LowAdherencePatient] = []
    unanswered: list[UnansweredPatient] = []
    not_sharing = 0
    for relationship, full_name in rows:
        if not has_active_consent(db, relationship.id, Scope.MEDICATIONS):
            not_sharing += 1
            continue
        patient_id = relationship.patient_id
        zone = ZoneInfo(patient_timezone(db, patient_id))
        today = now.astimezone(zone).date()
        start = datetime.combine(today - timedelta(days=ADHERENCE_DAYS - 1), time(0), tzinfo=zone)
        today_start = datetime.combine(today, time(0), tzinfo=zone)
        listed = list_occurrences(db, patient_id, start, now, now, shared_reminders_only=True)

        counts = {"taken": 0, "skipped": 0, "not_recorded": 0}
        waiting = []
        for item in listed:
            if item.status in counts:
                counts[item.status] += 1
            if item.status == "due" and item.scheduled_at >= today_start:
                waiting.append(item.scheduled_at)
        percent = taken_percent(counts["taken"], counts["skipped"])
        shown = False
        if percent is not None and percent < LOW_ADHERENCE_PERCENT:
            low.append(
                LowAdherencePatient(
                    patient_id=patient_id, full_name=full_name, taken_percent=percent, **counts
                )
            )
            shown = True
        if waiting:
            unanswered.append(
                UnansweredPatient(
                    patient_id=patient_id,
                    full_name=full_name,
                    unanswered=len(waiting),
                    earliest_at=min(waiting),
                )
            )
            shown = True
        if shown:
            _audit_patient(db, doctor, patient_id)
    db.commit()
    low.sort(key=lambda p: (p.taken_percent, p.full_name))
    unanswered.sort(key=lambda p: (-p.unanswered, p.earliest_at, p.full_name))
    return DoctorDashboard(
        low_adherence=low,
        unanswered_today=unanswered,
        patients=len(rows),
        patients_not_sharing_medications=not_sharing,
    )


def physiotherapist_dashboard(db: Session, physio: User) -> PhysiotherapistDashboard:
    rows = db.execute(
        select(Referral, RehabPlan, PatientProfile.full_name)
        .join(PatientProfile, PatientProfile.user_id == Referral.patient_id)
        .outerjoin(RehabPlan, RehabPlan.referral_id == Referral.id)
        .where(
            Referral.physiotherapist_id == physio.id,
            Referral.status == ReferralStatus.ACCEPTED,
        )
        .order_by(PatientProfile.full_name, Referral.id)
    ).all()
    now = clock.now()
    high: list[HighPainAnswer] = []
    quiet: list[QuietPlan] = []
    for referral, plan, full_name in rows:
        if plan is None or plan.status != PlanStatus.ACTIVE:
            continue
        exercises = list(db.scalars(select(Exercise).where(Exercise.plan_id == plan.id)))
        ids = [e.id for e in exercises]
        if not ids:
            continue
        names = {e.id: e.name for e in exercises}
        painful = db.scalars(
            select(ExerciseAdherenceLog)
            .where(
                ExerciseAdherenceLog.exercise_id.in_(ids),
                ExerciseAdherenceLog.pain_level >= HIGH_PAIN,
                ExerciseAdherenceLog.responded_at >= now - HIGH_PAIN_WINDOW,
            )
            .order_by(ExerciseAdherenceLog.responded_at.desc())
        ).all()
        for log in painful:
            high.append(
                HighPainAnswer(
                    referral_id=referral.id,
                    patient_name=full_name,
                    exercise_name=names[log.exercise_id],
                    pain_level=log.pain_level,
                    scheduled_at=log.scheduled_at,
                    responded_at=log.responded_at,
                )
            )
        versions = versions_by_source(db, SourceType.EXERCISE, ids)
        running_since = min(v.effective_from for vs in versions.values() for v in vs)
        had_occurrences = running_since <= now - QUIET_WINDOW and any(
            generate_occurrences(versions.get(i, []), now - QUIET_WINDOW, now) for i in ids
        )
        last_answer = db.scalar(
            select(func.max(ExerciseAdherenceLog.responded_at)).where(
                ExerciseAdherenceLog.exercise_id.in_(ids)
            )
        )
        is_quiet = had_occurrences and (last_answer is None or last_answer < now - QUIET_WINDOW)
        if is_quiet:
            quiet.append(
                QuietPlan(
                    referral_id=referral.id,
                    patient_name=full_name,
                    plan_title=plan.title,
                    last_answer_at=last_answer,
                )
            )
        if painful or is_quiet:
            audit_read(db, physio, referral, "dashboard")  # commits
    high.sort(key=lambda a: (-a.pain_level, -a.responded_at.timestamp()))
    return PhysiotherapistDashboard(high_pain=high, no_answers=quiet, accepted_referrals=len(rows))
