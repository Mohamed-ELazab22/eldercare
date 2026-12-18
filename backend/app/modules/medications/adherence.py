"""Answering an occurrence, and the adherence summary (FR-034, FR-036, FR-037; BR-017).

Recording an answer, in order:
1. The same client_operation_id again: the app is retrying a request whose reply it did
   not get. Return the answer already saved (200), create nothing (FR-037). If the id
   was used for a DIFFERENT answer, that is a client bug: 409 operation_id_reused.
2. The medication or reminder must be the patient's own (a deleted reminder counts as
   missing: 404). Stopped medications can still be answered for times before the stop.
3. scheduled_at must be a real occurrence of its schedule (422 not_an_occurrence).
4. Now must be inside the answer window: 1 hour before to 24 hours after (422).
5. An occurrence has at most one answer, and it is final: a second answer with a new
   client_operation_id gets 409 already_answered, with the existing answer (BR-017).
   The database's unique constraints decide this even when two requests race.
"""

import uuid
from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.medications.common import audit_read
from app.modules.medications.models import (
    DoctorMedication,
    MedicationAdherenceLog,
    PersonalReminder,
)
from app.modules.medications.occurrence_listing import (
    CLOSES_AFTER,
    OPENS_BEFORE,
    list_occurrences,
)
from app.modules.medications.occurrence_listing import to_out as occurrence_out
from app.modules.medications.schemas import (
    AdherenceCounts,
    AdherenceSummary,
    AnswerCreate,
    AnswerOut,
    SourceSummary,
)
from app.modules.scheduling.models import SourceType
from app.modules.scheduling.occurrences import find_occurrence
from app.modules.scheduling.versions import patient_timezone, versions_by_source


def answer_out(log: MedicationAdherenceLog) -> AnswerOut:
    if log.doctor_medication_id is not None:
        source_type, source_id = SourceType.DOCTOR_MEDICATION, log.doctor_medication_id
    else:
        source_type, source_id = SourceType.PERSONAL_REMINDER, log.personal_reminder_id
    return AnswerOut(
        id=log.id,
        source_type=source_type,
        source_id=source_id,
        scheduled_at=log.scheduled_at,
        response=log.response,
        responded_at=log.responded_at,
        client_operation_id=log.client_operation_id,
        schedule_version=log.schedule_version,
    )


def _same_request(log: MedicationAdherenceLog, patient: User, data: AnswerCreate) -> bool:
    out = answer_out(log)
    return (
        log.patient_id == patient.id
        and out.source_type == data.source_type
        and out.source_id == data.source_id
        and out.scheduled_at == data.scheduled_at
        and out.response == data.response
    )


def _by_operation_id(db: Session, operation_id: uuid.UUID) -> MedicationAdherenceLog | None:
    return db.scalar(
        select(MedicationAdherenceLog).where(
            MedicationAdherenceLog.client_operation_id == operation_id
        )
    )


def _replay(log: MedicationAdherenceLog, patient: User, data: AnswerCreate) -> AnswerOut:
    if not _same_request(log, patient, data):
        raise ApiError(
            409,
            "operation_id_reused",
            "This client_operation_id was already used for a different answer.",
        )
    return answer_out(log)


def _source_column(source_type: str):
    if source_type == SourceType.DOCTOR_MEDICATION:
        return MedicationAdherenceLog.doctor_medication_id
    return MedicationAdherenceLog.personal_reminder_id


def existing_answer(
    db: Session, source_type: str, source_id: uuid.UUID, scheduled_at: datetime
) -> MedicationAdherenceLog | None:
    return db.scalar(
        select(MedicationAdherenceLog).where(
            _source_column(source_type) == source_id,
            MedicationAdherenceLog.scheduled_at == scheduled_at,
        )
    )


def _ensure_own_source(db: Session, patient: User, data: AnswerCreate) -> None:
    if data.source_type == SourceType.DOCTOR_MEDICATION:
        found = db.scalar(
            select(DoctorMedication.id).where(
                DoctorMedication.id == data.source_id,
                DoctorMedication.patient_id == patient.id,
            )
        )
    else:
        found = db.scalar(
            select(PersonalReminder.id).where(
                PersonalReminder.id == data.source_id,
                PersonalReminder.patient_id == patient.id,
                PersonalReminder.is_deleted.is_(False),
            )
        )
    if found is None:
        raise ApiError(404, "source_not_found", "This medication or reminder was not found.")


def _already_answered(existing: MedicationAdherenceLog) -> ApiError:
    return ApiError(
        409,
        "already_answered",
        "This dose already has an answer, and an answer cannot be changed.",
        {"existing": answer_out(existing).model_dump(mode="json")},
    )


def record_answer(db: Session, patient: User, data: AnswerCreate) -> tuple[AnswerOut, bool]:
    """Returns the answer and whether it was created now (201) or replayed (200)."""
    previous = _by_operation_id(db, data.client_operation_id)
    if previous is not None:
        return _replay(previous, patient, data), False

    _ensure_own_source(db, patient, data)
    versions = versions_by_source(db, SourceType(data.source_type), [data.source_id])
    occurrence = find_occurrence(versions.get(data.source_id, []), data.scheduled_at)
    if occurrence is None:
        raise ApiError(422, "not_an_occurrence", "There is no dose at this time in the schedule.")

    now = clock.now()
    opens_at = occurrence.scheduled_at - OPENS_BEFORE
    closes_at = occurrence.scheduled_at + CLOSES_AFTER
    if not opens_at <= now <= closes_at:
        raise ApiError(
            422,
            "outside_answer_window",
            "An answer is accepted from 1 hour before until 24 hours after the dose time.",
            {"opens_at": opens_at.isoformat(), "closes_at": closes_at.isoformat()},
        )

    existing = existing_answer(db, data.source_type, data.source_id, occurrence.scheduled_at)
    if existing is not None:
        raise _already_answered(existing)

    log = MedicationAdherenceLog(
        patient_id=patient.id,
        scheduled_at=occurrence.scheduled_at,
        response=data.response,
        responded_at=now,
        client_operation_id=data.client_operation_id,
        schedule_version=occurrence.schedule_version,
    )
    setattr(log, _source_column(data.source_type).key, data.source_id)
    try:
        with db.begin_nested():  # a savepoint: a lost race rolls back only this insert
            db.add(log)
    except IntegrityError:
        # Another request saved an answer between our checks and this insert: either the
        # same request sent twice at once (same operation id) or a different answer.
        previous = _by_operation_id(db, data.client_operation_id)
        if previous is not None:
            return _replay(previous, patient, data), False
        existing = existing_answer(db, data.source_type, data.source_id, occurrence.scheduled_at)
        raise _already_answered(existing) from None
    db.commit()
    return answer_out(log), True


# --- the summary -----------------------------------------------------------------------

PERIODS = [7, 30]


def adherence_summary(
    db: Session, user: User, patient_id: uuid.UUID, days: int
) -> AdherenceSummary:
    """The last `days` local calendar days up to now (today included).

    Counts are kept separate and never merged into one score: Not Recorded is not
    "missed" (BR-010). A doctor sees doctor medications from every doctor and only the
    reminders the patient shares now (FR-030); the patient sees everything."""
    if days not in PERIODS:
        raise ApiError(
            422, "invalid_period", "The period must be 7 or 30 days.", {"allowed": PERIODS}
        )
    timezone = patient_timezone(db, patient_id)
    zone = ZoneInfo(timezone)
    now = clock.now()
    first_day = now.astimezone(zone).date() - timedelta(days=days - 1)
    start = datetime.combine(first_day, time(0), tzinfo=zone)
    is_patient = user.id == patient_id
    listed = list_occurrences(db, patient_id, start, now, now, shared_reminders_only=not is_patient)

    totals = AdherenceCounts()
    per_source: dict[uuid.UUID, SourceSummary] = {}
    counts: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for item in listed:
        setattr(totals, item.status, getattr(totals, item.status) + 1)
        counts[item.source_id][item.status] += 1
        if item.source_id not in per_source:
            out = occurrence_out(item)
            per_source[item.source_id] = SourceSummary(
                source_type=out.source_type,
                source_id=out.source_id,
                medication_name=out.medication_name,
                source_state=out.source_state,
                verification=out.verification,
            )
    for source_id, summary in per_source.items():
        for status, number in counts[source_id].items():
            setattr(summary, status, number)

    result = AdherenceSummary(
        days=days,
        period_start=start,
        period_end=now,
        timezone=timezone,
        totals=totals,
        by_source=sorted(per_source.values(), key=lambda s: (s.source_type, s.medication_name)),
        items=[occurrence_out(item) for item in reversed(listed)],
    )
    audit_read(db, user, patient_id, "adherence")
    return result
