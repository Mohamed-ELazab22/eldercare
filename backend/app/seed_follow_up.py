"""Demo data for the doctor's follow-up section (M14, ADR-040): step 8 of seed_story.

Adds (all invented):
- care relationships doctor2 – patient4 and doctor2 – patient5 with the `medications`
  scope only. Like doctor2 – patient1 in seed_rehab, this is an exception to the M2 rule
  that seeded links are not accepted: the follow-up section needs about four weeks of
  answers, which a live demo cannot create. If a link already exists it is used as it
  is; the step stops if it lacks `medications`, because it never changes a patient's
  consent choices;
- patient4: two free-text medicines from doctor2 (08:00; 08:00 and 20:00), entered 35 days
  ago, with every dose answered: evening doses mostly recorded as not taken and some
  morning ones too, so doctor2's section shows patient4 as "Higher" with reasons;
- patient5: one free-text medicine (08:00 and 20:00), entered 35 days ago, answered until a
  week ago, then only 2 answers in the last 7 days, so the section shows "Not enough data".
Today's doses are left unanswered for the live demo.

Nothing is written to the audit log or the notifications (set-up, not activity).
`python -m app.dev_reset` removes it all again.
"""

import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.scopes import Scope
from app.modules.care.models import CareRelationship, ConsentRecord, RelationshipStatus
from app.modules.medications.models import DoctorMedication, MappingStatus, MedicationAdherenceLog
from app.modules.scheduling.models import ScheduleVersion, SourceType
from app.modules.scheduling.occurrences import generate_occurrences
from app.modules.scheduling.schemas import Schedule
from app.modules.scheduling.versions import patient_timezone
from app.seed_demo import DEMO_EMAIL_DOMAIN
from app.seed_records import SeedError, _user
from app.seed_rehab import DOCTOR2_EMAIL

PATIENT4_EMAIL = f"patient4@{DEMO_EMAIL_DOMAIN}"
PATIENT5_EMAIL = f"patient5@{DEMO_EMAIL_DOMAIN}"
HISTORY_DAYS = 35

# (patient, entered name, dosage, times)
MEDICINES = (
    (PATIENT4_EMAIL, "Amlodipine", "5 مجم", ["08:00"]),
    (PATIENT4_EMAIL, "Metformin", "500 مجم", ["08:00", "20:00"]),
    (PATIENT5_EMAIL, "Bisoprolol", "5 مجم", ["08:00", "20:00"]),
)


def _patient4(days_back: int, hour: int) -> str:
    """Evening doses: not taken except every fourth day; morning doses: taken except every
    sixth day. Over the last 4 weeks about 65% of answered doses are taken."""
    if hour >= 17:
        return "taken" if days_back % 4 == 0 else "skipped"
    return "skipped" if days_back % 6 == 0 else "taken"


def _patient5(days_back: int, hour: int) -> str | None:
    """Everything taken until a week ago; in the last 7 days only two morning answers."""
    if days_back > 7:
        return "taken"
    return "taken" if hour < 17 and days_back in (5, 7) else None


ANSWERS = {PATIENT4_EMAIL: _patient4, PATIENT5_EMAIL: _patient5}


def _link(db: Session, patient_id: uuid.UUID, doctor_id: uuid.UUID) -> None:
    relationship = db.scalar(
        select(CareRelationship).where(
            CareRelationship.patient_id == patient_id,
            CareRelationship.doctor_id == doctor_id,
            CareRelationship.status == RelationshipStatus.ACTIVE,
        )
    )
    if relationship is not None:
        shared = db.scalar(
            select(ConsentRecord.id).where(
                ConsentRecord.relationship_id == relationship.id,
                ConsentRecord.scope == Scope.MEDICATIONS,
                ConsentRecord.revoked_at.is_(None),
            )
        )
        if shared is None:
            raise SeedError(
                "doctor2 is linked with a demo patient who does not share medications; "
                "the seed never changes consent. Reset the demo data first."
            )
        return
    relationship = CareRelationship(id=uuid.uuid4(), patient_id=patient_id, doctor_id=doctor_id)
    db.add(relationship)
    db.flush()
    db.add(ConsentRecord(relationship_id=relationship.id, scope=Scope.MEDICATIONS))


def seed_follow_up(db: Session) -> dict[str, int]:
    """Add both patients' links, medicines and answers, and commit. Returns counts, or {}
    when patient4 already has a medication."""
    patients = {email: _user(db, email) for email in ANSWERS}
    doctor = _user(db, DOCTOR2_EMAIL)
    if db.scalar(
        select(DoctorMedication.id).where(
            DoctorMedication.patient_id == patients[PATIENT4_EMAIL].id
        )
    ):
        return {}
    for patient in patients.values():
        _link(db, patient.id, doctor.id)

    now = clock.now()
    entered_at = now - timedelta(days=HISTORY_DAYS)
    answers = 0
    for email, name, dosage, times in MEDICINES:
        patient = patients[email]
        zone_name = patient_timezone(db, patient.id)
        zone = ZoneInfo(zone_name)
        plan = Schedule(
            kind="fixed_times", times=times, start_date=entered_at.astimezone(zone).date()
        )
        medication = DoctorMedication(
            id=uuid.uuid4(),
            patient_id=patient.id,
            doctor_id=doctor.id,
            entered_name=name,
            mapping_status=MappingStatus.UNMAPPED,
            dosage=dosage,
            schedule=plan.stored(),
            start_date=plan.start_date,
            created_at=entered_at,
            updated_at=entered_at,
        )
        db.add(medication)
        version = ScheduleVersion(
            source_type=SourceType.DOCTOR_MEDICATION,
            source_id=medication.id,
            version=1,
            schedule=plan.stored(),
            timezone=zone_name,
            effective_from=entered_at,
        )
        db.add(version)
        db.flush()
        today = now.astimezone(zone).date()
        for occurrence in generate_occurrences([version], entered_at, now):
            local = occurrence.scheduled_at.astimezone(zone)
            days_back = (today - local.date()).days
            response = ANSWERS[email](days_back, local.hour) if days_back >= 1 else None
            if response is None:
                continue
            delay = timedelta(minutes=90 if local.hour >= 17 else 20)
            db.add(
                MedicationAdherenceLog(
                    patient_id=patient.id,
                    doctor_medication_id=medication.id,
                    scheduled_at=occurrence.scheduled_at,
                    response=response,
                    responded_at=occurrence.scheduled_at + delay,
                    client_operation_id=uuid.uuid4(),
                    schedule_version=1,
                )
            )
            answers += 1
    db.commit()
    return {
        "care links (medications only)": len(patients),
        "medicines": len(MEDICINES),
        "answers": answers,
    }
