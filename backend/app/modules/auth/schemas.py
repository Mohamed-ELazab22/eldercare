"""Request and response bodies for /auth. Every request model forbids unknown fields, so
for example a "role" sent where it is not allowed is rejected (422) instead of ignored."""

import re
import uuid
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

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


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterRequest(StrictModel):
    email: Email
    password: NewPassword
    full_name: FullName
    # Only these three; there is no admin role (FR-008).
    role: Literal["patient", "doctor", "physiotherapist"]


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


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int  # access token lifetime in seconds
    user: UserOut
