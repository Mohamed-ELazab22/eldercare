import uuid
from typing import Literal

from pydantic import BaseModel


class Reason(BaseModel):
    # A feature name from features.FEATURES, or "baseline_last_week". The app turns it into
    # a fixed, neutral sentence (FR-093); the numbers fill that sentence.
    code: str
    value: int
    other: int | None = None


class FollowUpPatient(BaseModel):
    patient_id: uuid.UUID
    full_name: str
    status: Literal["higher", "moderate", "not_enough_data"]
    reasons: list[Reason] = []
    # For "not_enough_data": answered and all counted doses in the last 7 days.
    answered: int | None = None
    total: int | None = None


class FollowUpList(BaseModel):
    patients: list[FollowUpPatient]
    mode: Literal["model", "baseline"]
    trained_on: str
