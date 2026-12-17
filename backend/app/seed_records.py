"""Add synthetic medical records for patient1, so the M3 demo has something to show
(M3 decision 10).

Run from backend/ with the virtual environment active, after python -m app.seed_demo:

    python -m app.seed_records

Adds, for patient1@eldercare.example (all invented):
- 90 days of vital signs recorded by the patient (blood pressure and heart rate every
  3 days, weight every week, a few temperatures and oxygen saturations);
- medical history from the patient and from doctor1, one diagnosis and one allergy from
  doctor1, as if written at an earlier visit. doctor1 still sees none of it until
  patient1 links with doctor1 and grants the medical_records scope;
- one small generated PDF, uploaded by the patient, for the download demo.

It adds nothing if patient1 already has any record, and refuses to run when
ENVIRONMENT=production. Nothing is written to the audit log: this is set-up, not activity.
`python -m app.dev_reset` removes these records and the file again.
"""

import sys
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.storage import StorageService, get_storage
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.roles import Role
from app.modules.auth.models import User
from app.modules.records.documents import checked_mime_type
from app.modules.records.models import (
    Allergy,
    Diagnosis,
    MedicalDocument,
    MedicalHistoryEntry,
    VitalSign,
)
from app.modules.records.schemas import BloodPressure, SingleValue
from app.modules.records.vitals import checked_value
from app.seed_demo import DEMO_EMAIL_DOMAIN

PATIENT_EMAIL = f"patient1@{DEMO_EMAIL_DOMAIN}"
DOCTOR_EMAIL = f"doctor1@{DEMO_EMAIL_DOMAIN}"
RECORD_MODELS = (MedicalHistoryEntry, Diagnosis, Allergy, VitalSign, MedicalDocument)
DOCUMENT_TITLE = "تحاليل دم - مثال تجريبي"  # "Blood tests - demo example"


class SeedError(Exception):
    pass


def synthetic_pdf() -> bytes:
    """A one-page PDF that says it is synthetic. Built by hand so no PDF library is
    needed; the cross-reference table holds the byte offset of each object."""
    text = b"ElderCare demo document - synthetic data, not a real patient record."
    stream = b"BT /F1 14 Tf 50 780 Td (" + text + b") Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842]"
        b" /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
    ]
    pdf = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return pdf


def _vitals(now: datetime) -> list[tuple[str, BloodPressure | SingleValue, datetime]]:
    """A gentle, repeating pattern: enough to make the 7, 30 and 90-day charts readable."""
    readings = []
    for day in range(0, 90, 3):
        morning = (now - timedelta(days=day)).replace(hour=6, minute=30, second=0, microsecond=0)
        wave = (day // 3) % 5  # 0..4
        readings.append(
            ("blood_pressure", BloodPressure(systolic=128 + 3 * wave, diastolic=80 + wave), morning)
        )
        readings.append(("heart_rate", SingleValue(value=70 + 2 * wave), morning))
    for week in range(13):
        readings.append(
            ("weight", SingleValue(value=f"{74.0 - week * 0.2:.1f}"), now - timedelta(weeks=week))
        )
    for day, temperature, saturation in ((2, "36.8", 97), (20, "37.4", 96), (45, "36.6", 98)):
        when = now - timedelta(days=day, hours=3)
        readings.append(("temperature", SingleValue(value=temperature), when))
        readings.append(("oxygen_saturation", SingleValue(value=saturation), when))
    return readings


def _user(db: Session, email: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        raise SeedError(f"{email} does not exist. Run python -m app.seed_demo first.")
    return user


def seed_records(db: Session, storage: StorageService) -> dict[str, int]:
    """Add the records and commit. Returns how many of each were added ({} if patient1
    already had records)."""
    patient = _user(db, PATIENT_EMAIL)
    doctor = _user(db, DOCTOR_EMAIL)
    for model in RECORD_MODELS:
        if db.scalar(select(model.id).where(model.patient_id == patient.id).limit(1)):
            return {}

    now = datetime.now(UTC)
    vitals = [
        VitalSign(
            patient_id=patient.id,
            recorded_by_id=patient.id,
            recorder_role=Role.PATIENT,
            vital_type=vital_type,
            # The same checks as the API, so the demo data always passes them.
            value=checked_value(vital_type, value),
            measured_at=measured_at,
        )
        for vital_type, value, measured_at in _vitals(now)
    ]
    history = [
        MedicalHistoryEntry(
            patient_id=patient.id,
            recorded_by_id=patient.id,
            recorder_role=Role.PATIENT,
            category="chronic_condition",
            description="ارتفاع ضغط الدم منذ عدة سنوات",  # "High blood pressure for years"
            onset_date=date(2015, 1, 1),
        ),
        MedicalHistoryEntry(
            patient_id=patient.id,
            recorded_by_id=doctor.id,
            recorder_role=Role.DOCTOR,
            category="surgery",
            description="استبدال مفصل الركبة اليسرى",  # "Left knee replacement"
            onset_date=date(2021, 6, 15),
        ),
    ]
    diagnosis = Diagnosis(
        patient_id=patient.id,
        doctor_id=doctor.id,
        title="ارتفاع ضغط الدم الأساسي",  # "Essential hypertension"
        diagnosed_on=date(2015, 3, 10),
        notes="متابعة القياسات المنزلية",  # "Follow the home readings"
    )
    allergy = Allergy(
        patient_id=patient.id,
        doctor_id=doctor.id,
        allergen="البنسلين",  # "Penicillin"
        reaction="طفح جلدي",  # "Skin rash"
        severity="moderate",
    )
    db.add_all([*vitals, *history, diagnosis, allergy])

    pdf = synthetic_pdf()
    key = storage.save(pdf)
    db.add(
        MedicalDocument(
            patient_id=patient.id,
            uploaded_by_id=patient.id,
            title=DOCUMENT_TITLE,
            mime_type=checked_mime_type(pdf),
            size_bytes=len(pdf),
            storage_key=key,
        )
    )
    try:
        db.commit()
    except Exception:
        storage.delete(key)
        raise
    return {
        "vital signs": len(vitals),
        "medical history entries": len(history),
        "diagnoses": 1,
        "allergies": 1,
        "documents": 1,
    }


def main() -> None:
    settings = get_settings()
    if settings.environment == "production":
        sys.exit("Refusing to add demo records: ENVIRONMENT is production.")
    with get_session_factory()() as db:
        try:
            added = seed_records(db, get_storage())
        except SeedError as error:
            sys.exit(str(error))
    if not added:
        print(f"{PATIENT_EMAIL} already has records; nothing was added.")
        print("To start again: python -m app.dev_reset --confirm-delete-demo-activity")
        return
    print(f"Added for {PATIENT_EMAIL}:")
    for name, count in added.items():
        print(f"  {count:3} {name}")


if __name__ == "__main__":
    main()
