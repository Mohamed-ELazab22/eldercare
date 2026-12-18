"""Add synthetic medications, personal reminders and 10 days of answers for patient1, so
the M4 demo has a history to show (M4 decision 9).

Run from backend/ with the virtual environment active, after python -m app.seed_demo:

    python -m app.seed_medications

Adds, for patient1@eldercare.example (all invented):
- two medications prescribed by doctor1: one at 08:00 and 20:00, one at 14:00;
- two personal reminders: one shared with doctors (21:00), one private (13:00);
- answers for the last 10 days: mostly Taken, some Skipped, and some doses left without
  an answer, so the summary shows Not Recorded separately.
Everything is dated as if entered 10 days ago, with matching schedule versions, so the
7-day and 30-day summaries have data. Times use patient1's profile time zone.

doctor1 sees the medications only after patient1 links with doctor1 and grants the
medications scope (seeded links are not accepted, M2 decision). The command adds nothing
if patient1 already has a medication or reminder, refuses to run when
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
from app.modules.medications.models import (
    DoctorMedication,
    MedicationAdherenceLog,
    PersonalReminder,
)
from app.modules.scheduling.models import ScheduleVersion, SourceType
from app.modules.scheduling.occurrences import generate_occurrences
from app.modules.scheduling.schemas import Schedule
from app.modules.scheduling.versions import patient_timezone
from app.seed_records import DOCTOR_EMAIL, PATIENT_EMAIL, SeedError, _user

HISTORY_DAYS = 10

# (name, dosage, times) for doctor1's prescriptions; (name, note, times, shared) for the
# patient's own reminders. Names are generic medicine names; doses are illustrative only.
MEDICATIONS = [
    ("Metformin", "500 mg, 1 tablet after meals", ["08:00", "20:00"]),
    ("Amlodipine", "5 mg, 1 tablet", ["14:00"]),
]
REMINDERS = [
    ("Vitamin D", "1 capsule", ["21:00"], True),
    ("Calcium", "1 tablet", ["13:00"], False),
]


def _answer_for(index: int) -> str | None:
    """A fixed pattern: every 5th dose has no answer, every 7th is skipped."""
    if index % 5 == 4:
        return None
    return "skipped" if index % 7 == 3 else "taken"


def seed_medications(db: Session) -> dict[str, int]:
    """Add everything and commit. Returns how many of each were added ({} if patient1
    already had a medication or reminder)."""
    patient = _user(db, PATIENT_EMAIL)
    doctor = _user(db, DOCTOR_EMAIL)
    for model in (DoctorMedication, PersonalReminder):
        if db.scalar(select(model.id).where(model.patient_id == patient.id).limit(1)):
            return {}

    now = clock.now()
    entered_at = now - timedelta(days=HISTORY_DAYS)
    timezone = patient_timezone(db, patient.id)
    start_date = entered_at.astimezone(ZoneInfo(timezone)).date()

    def schedule(times: list[str]) -> Schedule:
        return Schedule(kind="fixed_times", times=times, start_date=start_date)

    sources: list[tuple[SourceType, DoctorMedication | PersonalReminder, Schedule]] = []
    for name, dosage, times in MEDICATIONS:
        plan = schedule(times)
        sources.append(
            (
                SourceType.DOCTOR_MEDICATION,
                DoctorMedication(
                    id=uuid.uuid4(),
                    patient_id=patient.id,
                    doctor_id=doctor.id,
                    entered_name=name,
                    dosage=dosage,
                    schedule=plan.stored(),
                    start_date=start_date,
                    created_at=entered_at,
                    updated_at=entered_at,
                ),
                plan,
            )
        )
    for name, note, times, shared in REMINDERS:
        plan = schedule(times)
        sources.append(
            (
                SourceType.PERSONAL_REMINDER,
                PersonalReminder(
                    id=uuid.uuid4(),
                    patient_id=patient.id,
                    medication_name=name,
                    dosage_note=note,
                    schedule=plan.stored(),
                    shared_with_doctors=shared,
                    created_at=entered_at,
                    updated_at=entered_at,
                ),
                plan,
            )
        )

    versions = []
    for source_type, record, plan in sources:
        db.add(record)
        version = ScheduleVersion(
            source_type=source_type,
            source_id=record.id,
            version=1,
            schedule=plan.stored(),
            timezone=timezone,
            effective_from=entered_at,
        )
        db.add(version)
        versions.append(version)
    db.flush()  # the records must exist before answers can point at them

    answers = 0
    index = 0
    for (source_type, record, _), version in zip(sources, versions, strict=True):
        for occurrence in generate_occurrences([version], entered_at, now):
            response = _answer_for(index)
            index += 1
            if response is None:
                continue
            log = MedicationAdherenceLog(
                patient_id=patient.id,
                scheduled_at=occurrence.scheduled_at,
                response=response,
                responded_at=occurrence.scheduled_at + timedelta(minutes=10),
                client_operation_id=uuid.uuid4(),
                schedule_version=1,
            )
            if source_type == SourceType.DOCTOR_MEDICATION:
                log.doctor_medication_id = record.id
            else:
                log.personal_reminder_id = record.id
            db.add(log)
            answers += 1
    db.commit()
    return {
        "doctor medications": len(MEDICATIONS),
        "personal reminders": len(REMINDERS),
        "answers": answers,
        "doses without an answer": index - answers,
    }


def main() -> None:
    if get_settings().environment == "production":
        sys.exit("Refusing to add demo medications: ENVIRONMENT is production.")
    with get_session_factory()() as db:
        try:
            added = seed_medications(db)
        except SeedError as error:
            sys.exit(str(error))
    if not added:
        print(f"{PATIENT_EMAIL} already has medications or reminders; nothing was added.")
        print("To start again: python -m app.dev_reset --confirm-delete-demo-activity")
        return
    print(f"Added for {PATIENT_EMAIL}:")
    for name, count in added.items():
        print(f"  {count:3} {name}")


if __name__ == "__main__":
    main()
