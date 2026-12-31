"""Add the M6 demo story: an accepted referral with a plan and a week of answers
(M6 decision 7, point K).

Run from backend/ with the virtual environment active, after python -m app.seed_demo:

    python -m app.seed_rehab

Adds (all invented):
- a care relationship doctor2 – patient1 with the rehabilitation scope only. This is
  the one exception to the M2 rule that seeded links are not accepted (M6 decision 7).
  If doctor2 and patient1 are already linked, that link is used as it is; the command
  stops if it lacks the rehabilitation scope, because it never changes a patient's
  consent choices;
- doctor2's referral of patient1 to physio1, consented by the patient and accepted by
  physio1 eight days ago (no documents shared);
- physio1's plan with 3 exercises, entered seven days ago;
- answers for the last seven days: mostly Done with low pain, some Not done, some left
  without an answer (Not Recorded stays derived), and exactly two painful answers
  (pain 7 and 8; 7 or above counts as high pain, FR-068).

The command adds nothing if patient1 already has a referral, refuses to run when
ENVIRONMENT=production, and writes nothing to the audit log (set-up, not activity).
`python -m app.dev_reset` removes it all again.
"""

import sys
import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.scopes import Scope
from app.modules.care.models import CareRelationship, ConsentRecord, RelationshipStatus
from app.modules.rehab.models import (
    Exercise,
    ExerciseAdherenceLog,
    ExerciseVersion,
    Referral,
    ReferralStatus,
    RehabPlan,
)
from app.modules.scheduling.models import ScheduleVersion, SourceType
from app.modules.scheduling.occurrences import generate_occurrences
from app.modules.scheduling.schemas import Schedule
from app.modules.scheduling.versions import patient_timezone
from app.seed_demo import DEMO_EMAIL_DOMAIN
from app.seed_records import PATIENT_EMAIL, SeedError, _user

DOCTOR2_EMAIL = f"doctor2@{DEMO_EMAIL_DOMAIN}"
PHYSIO1_EMAIL = f"physio1@{DEMO_EMAIL_DOMAIN}"
PLAN_DAYS = 7
PAINFUL = (7, 8)  # the two painful answers

# patient1 uses the app in Arabic, so the demo text is Arabic: formal in doctor2's
# referral to the physiotherapist, Egyptian colloquial where it speaks to the patient
# (she is female), as in the app's own wording.
REFERRAL = {
    "reason": "ضعف في الساقين وسقطتان هذا العام؛ تحتاج إلى تمارين للقوة والتوازن.",
    "goals": "النهوض من الكرسي دون مساعدة، والمشي 200 متر بعصا.",
    "precautions": "تتناول مميّعًا للدم (خطر الكدمات)؛ يُوقف التمرين عند الشعور بدوخة.",
}
PLAN_TITLE = "القوة والتوازن – 4 أسابيع"
PLAN_GOALS = "وقوف ومشي بأمان أكتر في البيت."
# (name, sets, repetitions, hold seconds, notes, local times)
EXERCISES = [
    ("القيام من الكرسي", 2, 8, None, "استخدمي كرسي ثابت بمساند.", ["10:00"]),
    ("رفع الكعبين مع السند على الرخامة", 2, 10, 3, "امسكي الرخامة بإيديكي الاتنين.", ["10:00"]),
    ("فرد الركبة وإنتي قاعدة", 3, 10, 5, "رجل واحدة كل مرة.", ["18:00"]),
]
DIFFICULTIES = ("easy", "ok", "ok", "hard")


def _skip_or_none(index: int) -> str | None:
    """A fixed pattern: every 6th occurrence has no answer, every 5th is Not done."""
    if index % 6 == 5:
        return None
    return "skipped" if index % 5 == 3 else "completed"


def _relationship(db: Session, patient_id: uuid.UUID, doctor_id: uuid.UUID) -> bool:
    """Use an existing doctor2–patient1 link or create one with the rehabilitation scope
    only. Returns True if it was created."""
    relationship = db.scalar(
        select(CareRelationship).where(
            CareRelationship.patient_id == patient_id,
            CareRelationship.doctor_id == doctor_id,
            CareRelationship.status == RelationshipStatus.ACTIVE,
        )
    )
    if relationship is not None:
        granted = db.scalar(
            select(ConsentRecord.id).where(
                ConsentRecord.relationship_id == relationship.id,
                ConsentRecord.scope == Scope.REHABILITATION,
                ConsentRecord.revoked_at.is_(None),
            )
        )
        if granted is None:
            raise SeedError(
                "doctor2 is linked to patient1 without the rehabilitation scope. Grant it in "
                "the app (patient1 > Care team), or reset with python -m app.dev_reset."
            )
        return False
    relationship = CareRelationship(id=uuid.uuid4(), patient_id=patient_id, doctor_id=doctor_id)
    db.add(relationship)
    db.flush()
    db.add(ConsentRecord(relationship_id=relationship.id, scope=Scope.REHABILITATION))
    return True


def seed_rehab(db: Session) -> dict[str, int]:
    """Add everything and commit. Returns how many of each were added ({} if patient1
    already has a referral)."""
    patient = _user(db, PATIENT_EMAIL)
    doctor = _user(db, DOCTOR2_EMAIL)
    physio = _user(db, PHYSIO1_EMAIL)
    if db.scalar(select(Referral.id).where(Referral.patient_id == patient.id).limit(1)):
        return {}

    created_link = _relationship(db, patient.id, doctor.id)
    now = clock.now()
    accepted_at = now - timedelta(days=PLAN_DAYS + 1)
    entered_at = now - timedelta(days=PLAN_DAYS)
    timezone = patient_timezone(db, patient.id)
    start_date = entered_at.astimezone(ZoneInfo(timezone)).date()

    referral = Referral(
        id=uuid.uuid4(),
        patient_id=patient.id,
        doctor_id=doctor.id,
        physiotherapist_id=physio.id,
        status=ReferralStatus.ACCEPTED,
        patient_consented_at=accepted_at - timedelta(hours=2),
        accepted_at=accepted_at,
        created_at=accepted_at - timedelta(hours=5),
        **REFERRAL,
    )
    db.add(referral)
    db.flush()
    plan = RehabPlan(
        id=uuid.uuid4(),
        referral_id=referral.id,
        patient_id=patient.id,
        physiotherapist_id=physio.id,
        title=PLAN_TITLE,
        goals=PLAN_GOALS,
        created_at=entered_at,
    )
    db.add(plan)
    db.flush()

    versions: list[tuple[Exercise, ScheduleVersion]] = []
    for name, sets, repetitions, hold, notes, times in EXERCISES:
        schedule = Schedule(kind="fixed_times", times=times, start_date=start_date)
        exercise = Exercise(
            id=uuid.uuid4(),
            plan_id=plan.id,
            patient_id=patient.id,
            name=name,
            sets=sets,
            repetitions=repetitions,
            hold_seconds=hold,
            notes=notes,
            schedule=schedule.stored(),
            created_at=entered_at,
        )
        db.add(exercise)
        db.flush()
        db.add(
            ExerciseVersion(
                exercise_id=exercise.id,
                version=1,
                name=name,
                sets=sets,
                repetitions=repetitions,
                hold_seconds=hold,
                notes=notes,
                effective_from=entered_at,
            )
        )
        version = ScheduleVersion(
            source_type=SourceType.EXERCISE,
            source_id=exercise.id,
            version=1,
            schedule=schedule.stored(),
            timezone=timezone,
            effective_from=entered_at,
        )
        db.add(version)
        versions.append((exercise, version))
    db.flush()

    occurrences = sorted(
        (occurrence.scheduled_at, exercise.id)
        for exercise, version in versions
        for occurrence in generate_occurrences([version], entered_at, now)
    )
    logs: list[ExerciseAdherenceLog] = []
    for index, (scheduled_at, exercise_id) in enumerate(occurrences):
        response = _skip_or_none(index)
        if response is None:
            continue
        done = response == "completed"
        log = ExerciseAdherenceLog(
            exercise_id=exercise_id,
            patient_id=patient.id,
            scheduled_at=scheduled_at,
            response=response,
            pain_level=1 + index % 4 if done else None,
            difficulty=DIFFICULTIES[index % len(DIFFICULTIES)] if done else None,
            responded_at=scheduled_at + timedelta(minutes=20),
            client_operation_id=uuid.uuid4(),
            schedule_version=1,
        )
        logs.append(log)
    done_logs = [log for log in logs if log.response == "completed"]
    if len(done_logs) < 2 * len(PAINFUL):
        raise SeedError("Not enough answers for the painful examples; run it later in the day.")
    # Two painful answers, spread over the week (the 2nd and the 2nd-to-last Done).
    for log, pain in zip((done_logs[1], done_logs[-2]), PAINFUL, strict=True):
        log.pain_level, log.difficulty = pain, "hard"
    db.add_all(logs)
    db.commit()
    return {
        "care relationship (rehabilitation scope)": int(created_link),
        "accepted referral": 1,
        "plan": 1,
        "exercises": len(EXERCISES),
        "answers": len(logs),
        "painful answers (pain 7+)": len(PAINFUL),
        "occurrences without an answer": len(occurrences) - len(logs),
    }


def main() -> None:
    if get_settings().environment == "production":
        sys.exit("Refusing to add the rehabilitation demo: ENVIRONMENT is production.")
    with get_session_factory()() as db:
        try:
            added = seed_rehab(db)
        except SeedError as error:
            sys.exit(str(error))
    if not added:
        print("patient1 already has a referral; nothing was added.")
        print("To start again: python -m app.dev_reset --confirm-delete-demo-activity")
        return
    print(f"Added for {PATIENT_EMAIL}, {DOCTOR2_EMAIL} and {PHYSIO1_EMAIL}:")
    for name, count in added.items():
        print(f"  {count:3} {name}")


if __name__ == "__main__":
    main()
