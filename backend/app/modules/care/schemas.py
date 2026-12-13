"""Request and response bodies for /invitations and /relationships (FR-011–FR-016)."""

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.core.scopes import ALL_SCOPES, Scope
from app.modules.auth.schemas import StrictModel

# Codes use letters and digits that cannot be confused when read aloud or typed:
# no 0/O and no 1/I (M2 decision 1). 32 characters, 8 positions.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
_CODE_RE = re.compile(f"^[{CODE_ALPHABET}]{{{CODE_LENGTH}}}$")


def normalize_code(value: str) -> str:
    """Accept what a person types ("abcd efgh", "ABCD-EFGH") and return "ABCDEFGH"."""
    code = re.sub(r"[\s-]", "", value).upper()
    if not _CODE_RE.match(code):
        raise ValueError("Enter the 8-character code, for example ABCD-EFGH.")
    return code


def format_code(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def _canonical_scopes(scopes: list[Scope]) -> list[Scope]:
    """Remove duplicates and keep the fixed order of the four scopes."""
    chosen = set(scopes)
    return [Scope(s) for s in ALL_SCOPES if s in chosen]


ScopeList = Annotated[list[Scope], Field(max_length=4), AfterValidator(_canonical_scopes)]
CodeIn = Annotated[str, StringConstraints(max_length=20), AfterValidator(normalize_code)]


class InvitationCreate(StrictModel):
    # Only a patient may attach scopes (FR-013); a doctor's request must leave this out.
    proposed_scopes: ScopeList | None = None


class CodeRequest(StrictModel):
    code: CodeIn


class AcceptRequest(StrictModel):
    code: CodeIn
    # Only a patient accepting a doctor's invitation chooses scopes here; an empty list
    # is allowed (the doctor then sees nothing, BR-002).
    scopes: ScopeList | None = None


InvitationState = Literal["pending", "accepted", "rejected", "expired", "cancelled"]


class InvitationOut(BaseModel):
    id: uuid.UUID
    code: str  # shown as XXXX-XXXX
    status: InvitationState  # "expired" also when a pending code has run out of time
    proposed_scopes: list[Scope] | None
    expires_at: datetime
    created_at: datetime


class InvitationList(BaseModel):
    items: list[InvitationOut]


class InviterOut(BaseModel):
    """What the person entering a code may see before accepting (FR-012, decision 4):
    a doctor's name, specialty and demo badge; a patient's name only."""

    role: Literal["patient", "doctor"]
    full_name: str
    specialty: str | None = None
    is_demo_account: bool | None = None


class InvitationPreview(BaseModel):
    inviter: InviterOut
    proposed_scopes: list[Scope] | None
    expires_at: datetime


class CounterpartOut(BaseModel):
    """The other side of a relationship. A doctor sees the patient's basic profile (name,
    age, gender; SRS 6.3) once the relationship exists; a patient sees the doctor's
    name, specialty and demo badge."""

    user_id: uuid.UUID
    role: Literal["patient", "doctor"]
    full_name: str
    specialty: str | None = None
    is_demo_account: bool | None = None
    age: int | None = None
    gender: str | None = None


class RelationshipOut(BaseModel):
    id: uuid.UUID
    status: Literal["active", "terminated"]
    created_at: datetime
    terminated_at: datetime | None
    scopes: list[Scope]  # active consents; always empty for an ended relationship
    counterpart: CounterpartOut


class RelationshipList(BaseModel):
    items: list[RelationshipOut]


class ScopesUpdate(StrictModel):
    # The full set the doctor should have from now on; [] removes everything.
    scopes: ScopeList


def age_on(birth_date: date | None, today: date) -> int | None:
    if birth_date is None:
        return None
    before_birthday = (today.month, today.day) < (birth_date.month, birth_date.day)
    return today.year - birth_date.year - before_birthday
