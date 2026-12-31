"""Profile request/response bodies (FR-005, FR-006, FR-007, FR-010).

PATCH semantics: only the fields present in the request change. Sending `null` clears an
optional field (for example gender or the emergency contact); required fields such as
full_name cannot be cleared.
"""

import re
import uuid
from datetime import date
from functools import lru_cache
from typing import Annotated, ClassVar, Literal
from zoneinfo import available_timezones

from pydantic import AfterValidator, BaseModel, StringConstraints, model_validator

from app.modules.auth.schemas import FullName, StrictModel

_PHONE_RE = re.compile(r"^\+?[0-9][0-9 -]{5,18}$")
_EARLIEST_BIRTH_DATE = date(1900, 1, 1)


def _check_phone(value: str) -> str:
    if not _PHONE_RE.match(value):
        raise ValueError("Enter a phone number with digits, spaces, or dashes (6–20 characters).")
    return value


@lru_cache
def _timezones() -> frozenset[str]:
    return frozenset(available_timezones())  # IANA names from the tzdata package


def _check_timezone(value: str) -> str:
    if value not in _timezones():
        raise ValueError("Unknown time zone. Use an IANA name such as Africa/Cairo.")
    return value


def _check_birth_date(value: date) -> date:
    if not _EARLIEST_BIRTH_DATE <= value <= date.today():
        raise ValueError("Date of birth must be between 1900-01-01 and today.")
    return value


Phone = Annotated[str, StringConstraints(strip_whitespace=True), AfterValidator(_check_phone)]
TimeZone = Annotated[str, AfterValidator(_check_timezone)]
BirthDate = Annotated[date, AfterValidator(_check_birth_date)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Institution = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]


class EmergencyContact(StrictModel):
    name: FullName
    phone: Phone
    relationship: ShortText | None = None


class PatchModel(StrictModel):
    """Base for PATCH bodies: listed fields may be omitted but must not be null."""

    NOT_NULLABLE: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="after")
    def _reject_null_for_required_fields(self):
        for name in self.NOT_NULLABLE:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be empty.")
        return self


class PatientProfileUpdate(PatchModel):
    NOT_NULLABLE: ClassVar[tuple[str, ...]] = ("full_name", "preferred_language", "timezone")

    full_name: FullName | None = None
    date_of_birth: BirthDate | None = None
    gender: Literal["male", "female"] | None = None
    preferred_language: Literal["ar", "en"] | None = None
    timezone: TimeZone | None = None
    emergency_contact: EmergencyContact | None = None


class ProviderProfileUpdate(PatchModel):
    NOT_NULLABLE: ClassVar[tuple[str, ...]] = ("full_name",)

    full_name: FullName | None = None
    # Checked against the list for the caller's role in the service.
    specialty: str | None = None
    demo_institution: Institution | None = None


class PatientProfileOut(BaseModel):
    user_id: uuid.UUID
    email: str
    role: Literal["patient"]
    full_name: str
    date_of_birth: date | None
    gender: Literal["male", "female"] | None
    preferred_language: Literal["ar", "en"]
    timezone: str
    emergency_contact: EmergencyContact | None


class ProviderProfileOut(BaseModel):
    user_id: uuid.UUID
    email: str
    role: Literal["doctor", "physiotherapist"]
    full_name: str
    specialty: str | None
    demo_institution: str | None
    # FR-007: the app shows a "demo account" badge; qualifications are not verified.
    is_demo_account: bool
    # FR-006: false until name, specialty, and demo institution are filled in.
    profile_completed: bool
    # ADR-042: "pending" until an operator approves the account; a pending account has no
    # patient access. Approval does not verify qualifications.
    verification_status: Literal["pending", "approved"]


class PhysiotherapistOut(BaseModel):
    """Directory entry: only what a doctor needs to choose a physiotherapist (no email)."""

    user_id: uuid.UUID
    full_name: str
    specialty: str
    demo_institution: str
    is_demo_account: bool


class PhysiotherapistDirectory(BaseModel):
    items: list[PhysiotherapistOut]
    total: int
