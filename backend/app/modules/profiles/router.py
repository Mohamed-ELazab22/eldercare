"""/profiles and /physiotherapists endpoints.

Patients and providers have different profile fields, so each has its own PATCH endpoint;
calling the other one returns 403. The role itself can never be changed (FR-004): no
request body has a role field, and unknown fields are rejected.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.access import CurrentUser, require_roles
from app.core.database import get_db
from app.core.roles import PROVIDER_ROLES, Role
from app.modules.auth.models import User
from app.modules.profiles import service
from app.modules.profiles.schemas import (
    PatientProfileOut,
    PatientProfileUpdate,
    PhysiotherapistDirectory,
    ProviderProfileOut,
    ProviderProfileUpdate,
)
from app.modules.profiles.specialties import PHYSIOTHERAPIST_SPECIALTIES

router = APIRouter(tags=["profiles"])

Db = Annotated[Session, Depends(get_db)]
Patient = Annotated[User, Depends(require_roles(Role.PATIENT))]
# A pending clinician may still complete their own profile (ADR-042).
Provider = Annotated[User, Depends(require_roles(*PROVIDER_ROLES, allow_pending=True))]
Doctor = Annotated[User, Depends(require_roles(Role.DOCTOR))]
PhysiotherapistSpecialty = Literal[PHYSIOTHERAPIST_SPECIALTIES]  # one of the codes


@router.get("/profiles/me")
def get_my_profile(user: CurrentUser, db: Db) -> PatientProfileOut | ProviderProfileOut:
    return service.get_my_profile(db, user)


@router.patch("/profiles/me/patient")
def update_patient_profile(body: PatientProfileUpdate, user: Patient, db: Db) -> PatientProfileOut:
    return service.update_patient_profile(db, user, body)


@router.patch("/profiles/me/provider")
def update_provider_profile(
    body: ProviderProfileUpdate, user: Provider, db: Db
) -> ProviderProfileOut:
    return service.update_provider_profile(db, user, body)


@router.get("/physiotherapists")
def list_physiotherapists(
    user: Doctor,
    db: Db,
    q: Annotated[str | None, Query(max_length=100, description="Part of the name")] = None,
    specialty: PhysiotherapistSpecialty | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PhysiotherapistDirectory:
    """Directory for doctors (FR-010)."""
    return service.list_physiotherapists(db, q, specialty, limit, offset)
