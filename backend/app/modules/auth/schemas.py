"""Request and response bodies for /auth. Every request model forbids unknown fields, so
for example a "role" sent where it is not allowed is rejected (422) instead of ignored."""

import re
import uuid
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    StrictBool,
    StringConstraints,
    model_validator,
)

from app.modules.auth.models import CONSENT_VERSION


def _must_be_ticked(value: bool) -> bool:
    if value is not True:
        raise ValueError("The consent box must be ticked.")
    return value


# Only a real ticked box counts: a strict boolean, so 1 or "true" is not taken as agreement.
TickedBox = Annotated[StrictBool, AfterValidator(_must_be_ticked)]

# A practical check, not full RFC 5322: one "@", no spaces, a dot in the domain.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not _EMAIL_RE.match(value):
        raise ValueError("Enter a valid email address.")
    return value


Email = Annotated[str, AfterValidator(_normalize_email)]
# M1 decision 3: 8–128 characters, no other rules. Passwords are never stripped or changed.
NewPassword = Annotated[str, StringConstraints(min_length=8, max_length=128)]
# For checking an existing password: no minimum (old rules may differ), same maximum.
AnyPassword = Annotated[str, StringConstraints(min_length=1, max_length=128)]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
RefreshTokenValue = Annotated[str, StringConstraints(min_length=1, max_length=200)]

# Arabic-Indic (٠-٩) and Persian (۰-۹) digits, as an Arabic keyboard may type them.
_TO_ASCII_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_DIGITS_RE = re.compile(r"^[0-9]{1,20}$")


def _normalize_syndicate_number(value: str) -> str:
    value = value.strip().translate(_TO_ASCII_DIGITS)
    if not _DIGITS_RE.match(value):
        raise ValueError("The syndicate number must be digits only (up to 20).")
    return value


SyndicateNumber = Annotated[str, AfterValidator(_normalize_syndicate_number)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterRequest(StrictModel):
    email: Email
    password: NewPassword
    full_name: FullName
    # Only these three; there is no admin role (FR-008).
    role: Literal["patient", "doctor", "physiotherapist"]
    # M16 (ADR-041): sign-up needs the ticked consent box and the version of the text
    # that was shown; an older text is refused, so nobody agrees to a text we no longer use.
    health_data_consent: TickedBox
    consent_version: Literal[CONSENT_VERSION]  # type: ignore[valid-type]
    # Patients only, both optional (the same fields as on the profile).
    gender: Literal["male", "female"] | None = None
    date_of_birth: date | None = None
    # Doctors and physiotherapists only, and required for them (ADR-042). Stored on the
    # clinician profile and shown to the operator who approves the account.
    syndicate_number: SyndicateNumber | None = None

    @model_validator(mode="after")
    def _patient_fields_only_for_patients(self) -> Self:
        if self.role != "patient" and (self.gender is not None or self.date_of_birth is not None):
            raise ValueError("Gender and date of birth are asked only for patient accounts.")
        if self.role == "patient" and self.syndicate_number is not None:
            raise ValueError("The syndicate number is asked only for clinician accounts.")
        if self.role != "patient" and self.syndicate_number is None:
            raise ValueError("Enter your syndicate registration number.")
        if self.date_of_birth is not None:
            # The profile's own rule (imported here: profiles.schemas imports this module).
            from app.modules.profiles.schemas import _check_birth_date

            _check_birth_date(self.date_of_birth)
        return self


class ConsentRequest(StrictModel):
    """An existing account agreeing to the current consent text (asked once at sign-in)."""

    health_data_consent: TickedBox
    consent_version: Literal[CONSENT_VERSION]  # type: ignore[valid-type]


class LoginRequest(StrictModel):
    email: Email
    password: AnyPassword


class RefreshRequest(StrictModel):
    refresh_token: RefreshTokenValue


class ChangePasswordRequest(StrictModel):
    current_password: AnyPassword
    new_password: NewPassword


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    role: str
    # M16: true until the account has agreed to the current consent text.
    consent_needed: bool = False


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int  # access token lifetime in seconds
    user: UserOut
