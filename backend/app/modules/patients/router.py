"""/patients/{patient_id}/... endpoints: data that belongs to one patient. Every route
here runs the central access policy first (patient_access); M3 and later add record
types with their consent scope."""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.access import patient_access
from app.core.database import get_db
from app.modules.care.schemas import age_on
from app.modules.profiles.models import PatientProfile

router = APIRouter(prefix="/patients", tags=["patients"])


class PatientBasicProfile(BaseModel):
    """What a related doctor may see without any consent scope (SRS 6.3)."""

    user_id: uuid.UUID
    full_name: str
    age: int | None
    gender: Literal["male", "female"] | None


@router.get("/{patient_id}/profile")
def get_basic_profile(
    patient_id: Annotated[uuid.UUID, Depends(patient_access(scope=None))],
    db: Annotated[Session, Depends(get_db)],
) -> PatientBasicProfile:
    """Basic profile of a patient: the patient themself, or a doctor with an active care
    relationship (no scope needed). Anyone else gets 403, written to the audit log."""
    profile = db.get(PatientProfile, patient_id)
    return PatientBasicProfile(
        user_id=patient_id,
        full_name=profile.full_name,
        age=age_on(profile.date_of_birth, datetime.now(UTC).date()),
        gender=profile.gender,
    )
