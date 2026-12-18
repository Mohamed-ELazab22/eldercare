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
