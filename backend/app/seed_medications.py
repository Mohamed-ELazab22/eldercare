"""Add synthetic medications, personal reminders and 10 days of answers, so the M4 and
M5 demos have something to show (M4 decision 9, M5 point M).

Run from backend/ with the virtual environment active, after python -m app.seed_demo and
the two catalog imports (python -m app.import_ddinter, then python -m app.import_catalog):

    python -m app.seed_medications

Adds (all invented, linked to catalog products so the safety check can use them):
- patient1: Glucophage (08:00 and 20:00) and Marevan (14:00) prescribed by doctor1; a
  personal reminder «فيتامين د» (vitamin D) shared with doctors and linked to the generic entry
  (21:00), and a private one, «كالسيوم» (calcium), not linked (13:00);
- patient2: Concor (08:00) prescribed by doctor1;
- answers for the last 10 days: mostly Taken, some Skipped, and some doses left without
  an answer, so the summary shows Not Recorded separately.
Everything is dated as if entered 10 days ago, with matching schedule versions, so the
7-day and 30-day summaries have data. Times use each patient's profile time zone.

The M5 story then runs live: doctor2 adds Cordarone for patient1 (a Major finding with
Marevan), then types "Diamicron MR 60 mg", which is not in the catalog (gliclazide is not
in DDInter), so the check is `incomplete`: the medicine cannot be checked, review it
manually. Norvasc + Concor is no longer an `incomplete` example: since the DDInter 2.0
drug pages (ADR-035) the pair is Moderate.

Doctors see the medications only after the patient links with them and grants the
medications scope (seeded links are not accepted, M2 decision). The seeded medications
have no safety check of their own: they stand for medicines already being taken. The
command adds nothing if either patient already has a medication or reminder, stops if
the catalog has not been imported, refuses to run when ENVIRONMENT=production, and
writes nothing to the audit log (set-up, not activity). `python -m app.dev_reset`
removes it all again (the imported catalog stays).
"""

import sys
import uuid
from dataclasses import dataclass
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.modules.medications.models import (
    DoctorMedication,
    MappingStatus,
    MedicationAdherenceLog,
    PersonalReminder,
)
from app.modules.safety.models import CatalogProduct, CatalogProductIngredient, Ingredient
from app.modules.scheduling.models import ScheduleVersion, SourceType
from app.modules.scheduling.occurrences import generate_occurrences
from app.modules.scheduling.schemas import Schedule
from app.modules.scheduling.versions import patient_timezone
from app.seed_demo import DEMO_EMAIL_DOMAIN
from app.seed_records import DOCTOR_EMAIL, PATIENT_EMAIL, SeedError, _user

HISTORY_DAYS = 10
PATIENT2_EMAIL = f"patient2@{DEMO_EMAIL_DOMAIN}"


@dataclass(frozen=True)
class DemoCatalog:
    """Which catalog entries the demo uses: brand product codes, and the ingredient name
    of the generic entry for the shared reminder. Tests pass synthetic ones."""

    glucophage: str = "EG-019"
    marevan: str = "EG-026"
    concor: str = "EG-001"
    reminder_generic: str = "Vitamin D"


NOT_IMPORTED = (
    "The medicine catalog is not imported. Run python -m app.import_ddinter and then "
    "python -m app.import_catalog first (see the README)."
)

# Doses are illustrative only. The demo patients use the app in Arabic, so the doctor
# types the dosage and the reminders in Arabic, as a real doctor or patient would.
# (patient, catalog entry, dosage, times) for doctor1's prescriptions
MEDICATIONS = [
    (PATIENT_EMAIL, "glucophage", "1000 مجم، قرص واحد بعد الأكل", ["08:00", "20:00"]),
    (PATIENT_EMAIL, "marevan", "5 مجم، قرص واحد", ["14:00"]),
    (PATIENT2_EMAIL, "concor", "5 مجم، قرص واحد", ["08:00"]),
]
# (patient, name, note, times, shared, linked to the generic entry) for own reminders
REMINDERS = [
    (PATIENT_EMAIL, "فيتامين د", "كبسولة واحدة", ["21:00"], True, True),
    (PATIENT_EMAIL, "كالسيوم", "قرص واحد", ["13:00"], False, False),
]


def _answer_for(index: int) -> str | None:
    """A fixed pattern: every 5th dose has no answer, every 7th is skipped."""
    if index % 5 == 4:
        return None
    return "skipped" if index % 7 == 3 else "taken"


def _products(db: Session, demo: DemoCatalog) -> dict[str, CatalogProduct]:
    """The demo's catalog products by entry name; SeedError if any is missing."""
    codes = {"glucophage": demo.glucophage, "marevan": demo.marevan, "concor": demo.concor}
    found = {
        row.product_code: row
        for row in db.scalars(
            select(CatalogProduct).where(
                CatalogProduct.product_code.in_(codes.values()),
                CatalogProduct.is_active.is_(True),
            )
        )
    }
    generic = db.scalar(
        select(CatalogProduct)
        .join(CatalogProductIngredient, CatalogProductIngredient.product_id == CatalogProduct.id)
        .join(Ingredient, Ingredient.id == CatalogProductIngredient.ingredient_id)
        .where(CatalogProduct.kind == "generic", Ingredient.name == demo.reminder_generic)
    )
    if generic is None or len(found) != len(codes):
        raise SeedError(NOT_IMPORTED)
    products = {entry: found[code] for entry, code in codes.items()}
    products["reminder_generic"] = generic
    return products


def seed_medications(db: Session, demo: DemoCatalog = DemoCatalog()) -> dict[str, int]:
    """Add everything and commit. Returns how many of each were added ({} if a demo
    patient already had a medication or reminder)."""
    patients = {email: _user(db, email) for email in (PATIENT_EMAIL, PATIENT2_EMAIL)}
    doctor = _user(db, DOCTOR_EMAIL)
    for patient in patients.values():
        for model in (DoctorMedication, PersonalReminder):
            if db.scalar(select(model.id).where(model.patient_id == patient.id).limit(1)):
                return {}
    products = _products(db, demo)

    now = clock.now()
    entered_at = now - timedelta(days=HISTORY_DAYS)
    timezones = {email: patient_timezone(db, p.id) for email, p in patients.items()}

    def schedule(email: str, times: list[str]) -> Schedule:
        start_date = entered_at.astimezone(ZoneInfo(timezones[email])).date()
        return Schedule(kind="fixed_times", times=times, start_date=start_date)

    sources: list[tuple[SourceType, DoctorMedication | PersonalReminder, Schedule, str]] = []
    for email, entry, dosage, times in MEDICATIONS:
        plan = schedule(email, times)
        product = products[entry]
        sources.append(
            (
                SourceType.DOCTOR_MEDICATION,
                DoctorMedication(
                    id=uuid.uuid4(),
                    patient_id=patients[email].id,
                    doctor_id=doctor.id,
                    entered_name=product.brand_name_en,
                    catalog_product_id=product.id,
                    mapping_status=MappingStatus.MAPPED,
                    dosage=dosage,
                    schedule=plan.stored(),
                    start_date=plan.start_date,
                    created_at=entered_at,
                    updated_at=entered_at,
                ),
                plan,
                email,
            )
        )
    for email, name, note, times, shared, linked in REMINDERS:
        plan = schedule(email, times)
        sources.append(
            (
                SourceType.PERSONAL_REMINDER,
                PersonalReminder(
                    id=uuid.uuid4(),
                    patient_id=patients[email].id,
                    medication_name=name,
                    catalog_product_id=products["reminder_generic"].id if linked else None,
                    dosage_note=note,
                    schedule=plan.stored(),
                    shared_with_doctors=shared,
                    created_at=entered_at,
                    updated_at=entered_at,
                ),
                plan,
                email,
            )
        )

    versions = []
    for source_type, record, plan, email in sources:
        db.add(record)
        version = ScheduleVersion(
            source_type=source_type,
            source_id=record.id,
            version=1,
            schedule=plan.stored(),
            timezone=timezones[email],
            effective_from=entered_at,
        )
        db.add(version)
        versions.append(version)
    db.flush()  # the records must exist before answers can point at them

    answers = 0
    index = 0
    for (source_type, record, _plan, email), version in zip(sources, versions, strict=True):
        for occurrence in generate_occurrences([version], entered_at, now):
            response = _answer_for(index)
            index += 1
            if response is None:
                continue
            log = MedicationAdherenceLog(
                patient_id=patients[email].id,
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
        print("A demo patient already has medications or reminders; nothing was added.")
        print("To start again: python -m app.dev_reset --confirm-delete-demo-activity")
        return
    print(f"Added for {PATIENT_EMAIL} and {PATIENT2_EMAIL}:")
    for name, count in added.items():
        print(f"  {count:3} {name}")


if __name__ == "__main__":
    main()
