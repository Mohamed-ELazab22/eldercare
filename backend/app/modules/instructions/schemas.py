"""Request and response bodies for instructions (FR-057–FR-063)."""

import uuid
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

from app.modules.auth.schemas import StrictModel
from app.modules.records.schemas import UtcDatetime, _no_nul

# May be blank (an empty field); a blank field is stored as null.
Text = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=4000), AfterValidator(_no_nul)
]


class InstructionContent(StrictModel):
    """The four fields (FR-059). Empty fields are allowed, but not all four."""

    goals: Text | None = None
    patient_instructions: Text | None = None
    rehab_instructions: Text | None = None
    precautions: Text | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> "InstructionContent":
        # Blank strings count as empty and are stored as null.
        for name in type(self).model_fields:
            if getattr(self, name) == "":
                setattr(self, name, None)
        if all(getattr(self, name) is None for name in type(self).model_fields):
            raise ValueError("Write at least one field.")
        return self


class InstructionCreate(StrictModel):
    recipient: Literal["patient", "physiotherapist"]
    referral_id: uuid.UUID | None = Field(
        default=None, description="Required for the physiotherapist, not allowed otherwise."
    )
    content: InstructionContent

    @model_validator(mode="after")
    def _referral_matches_recipient(self) -> "InstructionCreate":
        if (self.recipient == "physiotherapist") != (self.referral_id is not None):
            raise ValueError("referral_id is required for the physiotherapist, and only then.")
        return self


class InstructionRevise(StrictModel):
    content: InstructionContent


class PersonOut(BaseModel):
    user_id: uuid.UUID
    full_name: str


class VersionOut(BaseModel):
    version_number: int
    content: InstructionContent
    is_approved: bool
    approved_at: UtcDatetime | None
    created_at: UtcDatetime


class InstructionOut(BaseModel):
    """`current` is the delivered version (null while a voice draft is not approved).
    `history` is filled for the author doctor only; recipients see the current version."""

    id: uuid.UUID
    patient_id: uuid.UUID
    doctor: PersonOut
    recipient_role: Literal["patient", "physiotherapist"]
    referral_id: uuid.UUID | None
    origin: Literal["plain_text", "voice_ai"]
    status: Literal["draft", "approved", "rejected"]
    current: VersionOut | None
    history: list[VersionOut] | None = None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class InstructionList(BaseModel):
    items: list[InstructionOut]
