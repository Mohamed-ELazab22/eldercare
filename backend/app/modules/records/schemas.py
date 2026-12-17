"""Request and response bodies for medical records (FR-019–FR-025).

The recorder is never part of a request: it is always the logged-in user. An edit
(PATCH) changes only the fields that are sent.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, ClassVar, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    Field,
    StringConstraints,
    model_validator,
)

from app.modules.auth.schemas import StrictModel
from app.modules.profiles.schemas import PatchModel

EARLIEST_DATE = date(1900, 1, 1)


def _no_nul(value: str) -> str:
    # PostgreSQL text cannot hold the NUL character; refuse it here (422, not 500).
    if "\x00" in value:
        raise ValueError("The text contains a character that is not allowed.")
    return value


def _check_earliest(value: date) -> date:
    if value < EARLIEST_DATE:
        raise ValueError("The date must be 1900-01-01 or later.")
    return value


def _check_earliest_time(value: datetime) -> datetime:
    if value < datetime(EARLIEST_DATE.year, 1, 1, tzinfo=UTC):
        raise ValueError("The time must be in 1900 or later.")
    return value


def _text(max_length: int):
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length),
        AfterValidator(_no_nul),
    ]


# "Not in the future" depends on the patient's time zone, so the service checks it.
RecordDate = Annotated[date, AfterValidator(_check_earliest)]


class RecordUpdate(PatchModel):
    """Base for edits: at least one field must be sent."""

    @model_validator(mode="after")
    def _needs_a_change(self):
        if not self.model_fields_set:
            raise ValueError("Send at least one field to change.")
        return self


class RecorderOut(BaseModel):
    """Who recorded an entry. The app uses the role to label patient-entered and
    professional-entered content differently (BR-011)."""

    user_id: uuid.UUID
    role: Literal["patient", "doctor"]
    full_name: str


# Responses always use UTC, whatever offset the phone sent or the database session uses.
UtcDatetime = Annotated[datetime, AfterValidator(lambda value: value.astimezone(UTC))]


class _EntryOut(BaseModel):
    id: uuid.UUID
    recorder: RecorderOut
    created_at: UtcDatetime
    updated_at: UtcDatetime


# --- medical history ----------------------------------------------------------------

HistoryCategory = Literal["chronic_condition", "previous_condition", "surgery"]
Description = _text(1000)


class HistoryCreate(StrictModel):
    category: HistoryCategory
    description: Description
    onset_date: RecordDate | None = None


class HistoryUpdate(RecordUpdate):
    NOT_NULLABLE: ClassVar[tuple[str, ...]] = ("category", "description")

    category: HistoryCategory | None = None
    description: Description | None = None
    onset_date: RecordDate | None = None


class HistoryOut(_EntryOut):
    category: HistoryCategory
    description: str
    onset_date: date | None


class HistoryList(BaseModel):
    items: list[HistoryOut]


# --- diagnoses ----------------------------------------------------------------------

DiagnosisTitle = _text(200)
Notes = _text(2000)


class DiagnosisCreate(StrictModel):
    title: DiagnosisTitle
    diagnosed_on: RecordDate
    notes: Notes | None = None


class DiagnosisUpdate(RecordUpdate):
    NOT_NULLABLE: ClassVar[tuple[str, ...]] = ("title", "diagnosed_on")

    title: DiagnosisTitle | None = None
    diagnosed_on: RecordDate | None = None
    notes: Notes | None = None


class DiagnosisOut(_EntryOut):
    title: str
    diagnosed_on: date
    notes: str | None


class DiagnosisList(BaseModel):
    items: list[DiagnosisOut]


# --- allergies ----------------------------------------------------------------------

Severity = Literal["mild", "moderate", "severe"]
Allergen = _text(200)
Reaction = _text(500)


class AllergyCreate(StrictModel):
    allergen: Allergen
    reaction: Reaction
    severity: Severity


class AllergyUpdate(RecordUpdate):
    NOT_NULLABLE: ClassVar[tuple[str, ...]] = ("allergen", "reaction", "severity")

    allergen: Allergen | None = None
    reaction: Reaction | None = None
    severity: Severity | None = None


class AllergyOut(_EntryOut):
    allergen: str
    reaction: str
    severity: Severity


class AllergyList(BaseModel):
    items: list[AllergyOut]


# --- vital signs --------------------------------------------------------------------

VitalType = Literal["blood_pressure", "heart_rate", "temperature", "oxygen_saturation", "weight"]
# A time without an offset is refused: the server must not guess the time zone.
MeasuredAt = Annotated[AwareDatetime, AfterValidator(_check_earliest_time)]


class BloodPressure(StrictModel):
    systolic: int
    diastolic: int


class SingleValue(StrictModel):
    """Every vital sign except blood pressure. At most one decimal place."""

    value: Annotated[Decimal, Field(max_digits=6, decimal_places=1)]


class VitalCreate(StrictModel):
    """`value` is {"systolic": 130, "diastolic": 85} for blood_pressure and {"value": 72}
    for the others. The service checks the limits of SRS 6.7."""

    vital_type: VitalType
    value: BloodPressure | SingleValue
    measured_at: MeasuredAt


class VitalUpdate(RecordUpdate):
    NOT_NULLABLE: ClassVar[tuple[str, ...]] = ("value", "measured_at")

    value: BloodPressure | SingleValue | None = None
    measured_at: MeasuredAt | None = None


class VitalOut(_EntryOut):
    vital_type: VitalType
    value: dict[str, int | float]
    measured_at: UtcDatetime


class VitalList(BaseModel):
    items: list[VitalOut]
    total: int  # matching entries, so the app knows whether there are more pages


# --- documents ----------------------------------------------------------------------

DocumentTitle = _text(120)


class DocumentOut(BaseModel):
    """Metadata only. Where the file is stored is never part of a response."""

    id: uuid.UUID
    title: str
    mime_type: Literal["application/pdf", "image/jpeg", "image/png"]
    size_bytes: int
    recorder: RecorderOut  # who uploaded it
    created_at: UtcDatetime


class DocumentList(BaseModel):
    items: list[DocumentOut]
