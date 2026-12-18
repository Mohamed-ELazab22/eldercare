"""Request and response bodies for medications, personal reminders, occurrences and
adherence (FR-027–FR-037).

Every response item carries `record_type`, so the app can never show a personal reminder
as a prescription (FR-031, BR-006). Responses use UTC times.
"""

import uuid
from datetime import date
from typing import ClassVar, Literal

from pydantic import BaseModel, Field

from app.modules.auth.schemas import StrictModel
from app.modules.records.schemas import RecordUpdate, UtcDatetime, _text
from app.modules.scheduling.schemas import Schedule

MedicationName = _text(200)
Dosage = _text(200)
Instructions = _text(1000)
StopReason = _text(200)

# --- doctor-managed medications (FR-027, FR-028) ------------------------------------


class MedicationCreate(StrictModel):
    """A free-text name for now: catalog products and their active ingredients arrive in
    M5 (FR-027, FR-038), so every medication is saved as `unmapped`."""

    entered_name: MedicationName
    dosage: Dosage = Field(examples=["1 tablet 5 mg"])
    instructions: Instructions | None = Field(default=None, examples=["After breakfast"])
    schedule: Schedule


class MedicationUpdate(RecordUpdate):
    """The name cannot change: a different medicine is a new prescription (and, from M5,
    gets its own safety check). A schedule change starts a new schedule version."""

    NOT_NULLABLE: ClassVar[tuple[str, ...]] = ("dosage", "schedule")

    dosage: Dosage | None = None
    instructions: Instructions | None = None
    schedule: Schedule | None = None


class MedicationStop(StrictModel):
    reason: StopReason | None = None


class PersonOut(BaseModel):
    user_id: uuid.UUID
    full_name: str


class MedicationOut(BaseModel):
    record_type: Literal["doctor_medication"] = "doctor_medication"
    id: uuid.UUID
    patient_id: uuid.UUID
    prescriber: PersonOut
    entered_name: str
    mapping_status: Literal["mapped", "unmapped"]
    dosage: str
    instructions: str | None
    schedule: Schedule
    status: Literal["active", "stopped"]
    # status, plus "completed" once the end date has passed (derived, never stored)
    state: Literal["active", "stopped", "completed"]
    stopped_at: UtcDatetime | None
    stopped_reason: str | None
    version: int
    created_at: UtcDatetime
    updated_at: UtcDatetime


class MedicationList(BaseModel):
    items: list[MedicationOut]


def medication_state(status: str, end_date: date | None, today: date) -> str:
    if status == "active" and end_date is not None and end_date < today:
        return "completed"
    return status


# --- personal reminders (FR-029, FR-030) ---------------------------------------------

DosageNote = _text(200)


class ReminderCreate(StrictModel):
    medication_name: MedicationName
    dosage_note: DosageNote | None = None
    schedule: Schedule
    shared_with_doctors: bool = Field(
        default=False,
        description="Linked doctors with the medications scope will see it, labelled "
        '"patient-reported, unverified".',
    )


class ReminderUpdate(RecordUpdate):
    """A schedule change starts a new schedule version."""

    NOT_NULLABLE: ClassVar[tuple[str, ...]] = (
        "medication_name",
        "schedule",
        "shared_with_doctors",
    )

    medication_name: MedicationName | None = None
    dosage_note: DosageNote | None = None
    schedule: Schedule | None = None
    shared_with_doctors: bool | None = None


class ReminderOut(BaseModel):
    record_type: Literal["personal_reminder"] = "personal_reminder"
    # Always the same label: the patient entered it and no doctor has checked it (FR-030).
    verification: Literal["patient_reported_unverified"] = "patient_reported_unverified"
    id: uuid.UUID
    patient_id: uuid.UUID
    medication_name: str
    dosage_note: str | None
    schedule: Schedule
    shared_with_doctors: bool
    version: int
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ReminderList(BaseModel):
    items: list[ReminderOut]


# --- occurrences (FR-032, FR-035; SRS 6.5 rule 3) ------------------------------------

OccurrenceStatus = Literal["taken", "skipped", "due", "not_recorded"]


class AnswerWindow(BaseModel):
    """When an answer is accepted: from 1 hour before until 24 hours after (rule 4)."""

    opens_at: UtcDatetime
    closes_at: UtcDatetime


class OccurrenceOut(BaseModel):
    source_type: Literal["doctor_medication", "personal_reminder"]
    source_id: uuid.UUID
    # Shown in the app after tapping a notification; never put in notification text.
    medication_name: str
    dosage: str | None
    scheduled_at: UtcDatetime
    schedule_version: int
    # taken/skipped if answered; otherwise due until 24 hours after, then not_recorded.
    # not_recorded is derived and never means missed or not taken (BR-010).
    status: OccurrenceStatus
    answer_window: AnswerWindow
    responded_at: UtcDatetime | None = None
    # active, stopped (doctor medication) or deleted (personal reminder). An occurrence
    # from before a stop can still be answered; a deleted reminder's cannot.
    source_state: Literal["active", "stopped", "deleted"]
    # Personal reminders are patient-reported and unverified (FR-030).
    verification: Literal["prescribed", "patient_reported_unverified"]


class OccurrenceList(BaseModel):
    items: list[OccurrenceOut]
    timezone: str = Field(description="The patient's profile time zone (it wins over the phone's).")
    server_time: UtcDatetime
