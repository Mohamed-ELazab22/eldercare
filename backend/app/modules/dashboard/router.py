"""Dashboard and Patient progress endpoints (FR-026, FR-067, FR-068; ADR-031)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.access import CurrentUser, require_roles
from app.core.database import get_db
from app.core.roles import Role
from app.modules.adherence_risk import service as follow_up_service
from app.modules.adherence_risk.schemas import FollowUpList
from app.modules.auth.models import User
from app.modules.dashboard import progress, service
from app.modules.dashboard.schemas import (
    DoctorDashboard,
    PatientProgress,
    PhysiotherapistDashboard,
)

Db = Annotated[Session, Depends(get_db)]
Doctor = Annotated[User, Depends(require_roles(Role.DOCTOR))]
Physiotherapist = Annotated[User, Depends(require_roles(Role.PHYSIOTHERAPIST))]

dashboard_router = APIRouter(prefix="/dashboard", tags=["dashboard"])
progress_router = APIRouter(tags=["progress"])


@dashboard_router.get("/doctor", response_model=DoctorDashboard)
def doctor_dashboard(user: Doctor, db: Db) -> DoctorDashboard:
    """Low adherence, then unanswered doses today, for patients sharing medications."""
    return service.doctor_dashboard(db, user)


@dashboard_router.get("/doctor/follow-up", response_model=FollowUpList)
def doctor_follow_up(user: Doctor, db: Db) -> FollowUpList:
    """Patients who may need a follow-up this week (ADR-040): an early-warning aid trained
    on synthetic data, for doctors only, within the medications scope."""
    return follow_up_service.follow_up(db, user)


@dashboard_router.get("/physiotherapist", response_model=PhysiotherapistDashboard)
def physiotherapist_dashboard(user: Physiotherapist, db: Db) -> PhysiotherapistDashboard:
    """High pain answers, then plans with no answers for 3 days (accepted referrals)."""
    return service.physiotherapist_dashboard(db, user)


@progress_router.get("/patients/{patient_id}/progress", response_model=PatientProgress)
def patient_progress(
    patient_id: uuid.UUID, user: CurrentUser, db: Db, request: Request
) -> PatientProgress:
    """Weekly adherence, pain over time and events, each part within consent scopes."""
    return progress.patient_progress(db, user, patient_id, request)


@progress_router.get("/referrals/{referral_id}/progress", response_model=PatientProgress)
def referral_progress(
    referral_id: uuid.UUID, user: CurrentUser, db: Db, request: Request
) -> PatientProgress:
    """The physiotherapist of an accepted referral: pain and events of that referral."""
    return progress.referral_progress(db, user, referral_id, request)
