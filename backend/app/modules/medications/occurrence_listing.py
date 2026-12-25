"""A patient's occurrences with their status (FR-032, FR-035; SRS 6.5 rules 3 and 4).

Used by GET /me/occurrences (the patient's Home screen and the phone's reminders) and by
the adherence summary. Status is decided here, at request time, and never stored:
- taken / skipped: an answer exists;
- due: no answer and less than 24 hours have passed since the occurrence (this includes
  occurrences still in the future);
- not_recorded: no answer and more than 24 hours have passed. It never means missed
  (BR-010): the patient may simply not have answered in the app.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.medications.models import (
    DoctorMedication,
    MedicationAdherenceLog,
    PersonalReminder,
)
from app.modules.medications.schemas import AnswerWindow, OccurrenceList, OccurrenceOut
from app.modules.safety.models import CatalogProduct
from app.modules.scheduling.models import SourceType
from app.modules.scheduling.occurrences import generate_occurrences
from app.modules.scheduling.versions import patient_timezone, versions_by_source

OPENS_BEFORE = timedelta(hours=1)
CLOSES_AFTER = timedelta(hours=24)


@dataclass(frozen=True)
class Listed:
    source_type: SourceType
    source_id: uuid.UUID
    medication_name: str
    medication_name_ar: str | None
    dosage: str | None
    source_state: str
    scheduled_at: datetime
    schedule_version: int
    status: str
    responded_at: datetime | None

    @property
    def opens_at(self) -> datetime:
        return self.scheduled_at - OPENS_BEFORE

    @property
    def closes_at(self) -> datetime:
        return self.scheduled_at + CLOSES_AFTER


def status_of(scheduled_at: datetime, response: str | None, now: datetime) -> str:
    if response is not None:
        return response
    return "due" if now < scheduled_at + CLOSES_AFTER else "not_recorded"


def list_occurrences(
    db: Session,
    patient_id: uuid.UUID,
    start: datetime,
    end: datetime,
    now: datetime,
    shared_reminders_only: bool,
) -> list[Listed]:
    """All occurrences of the patient's medications and reminders in [start, end), in
    time order. Stopped medications and deleted reminders are included for the time when
    they were running (their schedule versions end when they were stopped or deleted).

    shared_reminders_only=True is the doctor's view: only reminders shared now and not
    deleted (FR-030)."""
    medications = db.scalars(
        select(DoctorMedication).where(DoctorMedication.patient_id == patient_id)
    ).all()
    reminder_query = select(PersonalReminder).where(PersonalReminder.patient_id == patient_id)
    if shared_reminders_only:
        reminder_query = reminder_query.where(
            PersonalReminder.shared_with_doctors.is_(True),
            PersonalReminder.is_deleted.is_(False),
        )
    reminders = db.scalars(reminder_query).all()

    logs = db.scalars(
        select(MedicationAdherenceLog).where(
            MedicationAdherenceLog.patient_id == patient_id,
            MedicationAdherenceLog.scheduled_at >= start,
            MedicationAdherenceLog.scheduled_at < end,
        )
    ).all()
    answers = {
        (log.doctor_medication_id or log.personal_reminder_id, log.scheduled_at): log
        for log in logs
    }

    # The Arabic brand name of a linked catalog product, so an Arabic-speaking patient
    # can read it; free text and generic entries have none and keep the entered name.
    linked = {row.catalog_product_id for row in [*medications, *reminders]} - {None}
    arabic = dict(
        db.execute(
            select(CatalogProduct.id, CatalogProduct.brand_name_ar).where(
                CatalogProduct.id.in_(linked)
            )
        ).all()
        if linked
        else []
    )

    sources = [
        (
            SourceType.DOCTOR_MEDICATION,
            row.id,
            row.entered_name,
            arabic.get(row.catalog_product_id),
            row.dosage,
            row.status,
        )
        for row in medications
    ] + [
        (
            SourceType.PERSONAL_REMINDER,
            row.id,
            row.medication_name,
            arabic.get(row.catalog_product_id),
            row.dosage_note,
            "deleted" if row.is_deleted else "active",
        )
        for row in reminders
    ]
    versions = {
        **versions_by_source(db, SourceType.DOCTOR_MEDICATION, [row.id for row in medications]),
        **versions_by_source(db, SourceType.PERSONAL_REMINDER, [row.id for row in reminders]),
    }

    listed: list[Listed] = []
    for source_type, source_id, name, name_ar, dosage, state in sources:
        for occurrence in generate_occurrences(versions.get(source_id, []), start, end):
            log = answers.get((source_id, occurrence.scheduled_at))
            listed.append(
                Listed(
                    source_type=source_type,
                    source_id=source_id,
                    medication_name=name,
                    medication_name_ar=name_ar,
                    dosage=dosage,
                    source_state=state,
                    scheduled_at=occurrence.scheduled_at,
                    schedule_version=occurrence.schedule_version,
                    status=status_of(occurrence.scheduled_at, log and log.response, now),
                    responded_at=log.responded_at if log else None,
                )
            )
    listed.sort(key=lambda item: (item.scheduled_at, item.medication_name, str(item.source_id)))
    return listed


MAX_RANGE = timedelta(days=31)


def to_out(item: Listed) -> OccurrenceOut:
    return OccurrenceOut(
        source_type=item.source_type,
        source_id=item.source_id,
        medication_name=item.medication_name,
        medication_name_ar=item.medication_name_ar,
        dosage=item.dosage,
        source_state=item.source_state,
        scheduled_at=item.scheduled_at,
        schedule_version=item.schedule_version,
        status=item.status,
        answer_window=AnswerWindow(opens_at=item.opens_at, closes_at=item.closes_at),
        responded_at=item.responded_at,
        verification=(
            "prescribed"
            if item.source_type == SourceType.DOCTOR_MEDICATION
            else "patient_reported_unverified"
        ),
    )


def my_occurrences(db: Session, patient: User, start: datetime, end: datetime) -> OccurrenceList:
    """The patient's own occurrences in [start, end), at most 31 days."""
    if end <= start or end - start > MAX_RANGE:
        raise ApiError(
            422,
            "invalid_range",
            "`to` must be after `from`, and the range at most 31 days.",
            {"max_days": MAX_RANGE.days},
        )
    now = clock.now()
    items = list_occurrences(db, patient.id, start, end, now, shared_reminders_only=False)
    return OccurrenceList(
        items=[to_out(item) for item in items],
        timezone=patient_timezone(db, patient.id),
        server_time=now,
    )
