"""The patient changes their time zone (SRS 6.5 rule 5, M4 point A).

Every running schedule ends its current version now and continues, unchanged, in the new
zone. Past occurrences keep the times they really had, so answers already given still
match them and no false Not Recorded appears. M6: exercises of active plans too.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.modules.medications.models import DoctorMedication, MedicationStatus, PersonalReminder
from app.modules.rehab.plans import rezone_exercises
from app.modules.scheduling.models import SourceType
from app.modules.scheduling.schemas import Schedule
from app.modules.scheduling.versions import replace_version


def rezone_schedules(db: Session, patient_id: uuid.UUID, timezone: str) -> None:
    """Called by the profile service; the caller commits, together with the profile."""
    now = clock.now()
    medications = db.scalars(
        select(DoctorMedication)
        .where(
            DoctorMedication.patient_id == patient_id,
            DoctorMedication.status == MedicationStatus.ACTIVE,
        )
        .with_for_update()
    ).all()
    reminders = db.scalars(
        select(PersonalReminder)
        .where(PersonalReminder.patient_id == patient_id, PersonalReminder.is_deleted.is_(False))
        .with_for_update()
    ).all()
    for source_type, rows in (
        (SourceType.DOCTOR_MEDICATION, medications),
        (SourceType.PERSONAL_REMINDER, reminders),
    ):
        for entry in rows:
            schedule = Schedule.model_validate(entry.schedule)
            entry.version = replace_version(db, source_type, entry.id, schedule, timezone, now)
    rezone_exercises(db, patient_id, timezone, now)
