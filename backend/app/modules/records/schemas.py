"""Request and response bodies for medical records (FR-019–FR-025).

The recorder is never part of a request: it is always the logged-in user. An edit
(PATCH) changes only the fields that are sent.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, ClassVar, Literal

from pydantic import AfterValidator, BaseModel, StringConstraints, model_validator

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


class _EntryOut(BaseModel):
    id: uuid.UUID
    recorder: RecorderOut
    created_at: datetime
    updated_at: datetime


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
