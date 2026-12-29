"""Referral and rehabilitation endpoints (FR-047–FR-056a).

- /patients/{patient_id}/referrals: create (doctor with the rehabilitation scope) and
  list (the patient, or a doctor with that scope). Runs require_access() first.
- /referrals: the physiotherapist's referrals.
- /referrals/{referral_id}/...: one referral, its plan, exercises, occurrences and
  reports. Runs require_referral() (core/access.py) in the service, which decides who
  may see or do what for this one referral (M6 point C).
- /adherence/exercises: the patient answers an exercise occurrence.

On routes for one role only, the role is checked first: `user` must stay before the
other dependencies in those functions.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.adapters.storage import StorageService, get_storage
from app.core.access import CurrentUser, patient_access, require_roles
from app.core.database import get_db
from app.core.roles import Role
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.rehab import answers, plans, referrals, reports
from app.modules.rehab.schemas import (
    AnyReferral,
    CommentCreate,
    CommentOut,
    ExerciseAnswerCreate,
    ExerciseAnswerOut,
    ExerciseCreate,
    ExerciseOut,
    ExerciseUpdate,
    MyExerciseOccurrences,
    OccurrenceList,
    PlanComplete,
    PlanCreate,
    PlanOut,
    PlanUpdate,
    ReferralConsent,
    ReferralCreate,
    ReferralList,
    ReferralOut,
    ReferralReject,
    ReportCreate,
    ReportCreateText,
    ReportHistory,
    ReportList,
    ReportOut,
)

Db = Annotated[Session, Depends(get_db)]
Storage = Annotated[StorageService, Depends(get_storage)]
Doctor = Annotated[User, Depends(require_roles(Role.DOCTOR))]
Patient = Annotated[User, Depends(require_roles(Role.PATIENT))]
Physio = Annotated[User, Depends(require_roles(Role.PHYSIOTHERAPIST))]
ReadRehab = Annotated[uuid.UUID, Depends(patient_access(Scope.REHABILITATION, "read"))]
WriteRehab = Annotated[uuid.UUID, Depends(patient_access(Scope.REHABILITATION, "write"))]

patient_referrals_router = APIRouter(prefix="/patients/{patient_id}", tags=["rehabilitation"])
referrals_router = APIRouter(prefix="/referrals", tags=["rehabilitation"])
exercise_adherence_router = APIRouter(prefix="/adherence", tags=["rehabilitation"])
me_exercises_router = APIRouter(prefix="/me", tags=["rehabilitation"])


@patient_referrals_router.post("/referrals", status_code=201)
def create_referral(
    user: Doctor, patient_id: WriteRehab, body: ReferralCreate, request: Request, db: Db
) -> ReferralOut:
    """A referral to a physiotherapist from the directory (FR-047). It starts as
    awaiting_patient_consent, hidden from the physiotherapist (FR-048). Proposing
    documents needs the documents scope too."""
    return referrals.create_referral(db, user, patient_id, body, request)


@patient_referrals_router.get("/referrals")
def list_patient_referrals(patient_id: ReadRehab, user: CurrentUser, db: Db) -> ReferralList:
    return referrals.list_for_patient(db, user, patient_id)


@referrals_router.get("")
def list_my_referrals(user: Physio, db: Db) -> ReferralList:
    """The physiotherapist's referrals, each at what they may see: the Limited Referral
    Preview before acceptance, everything while accepted (FR-049, FR-050)."""
    return referrals.list_for_physiotherapist(db, user)


@referrals_router.get("/{referral_id}")
def get_referral(
    referral_id: uuid.UUID, request: Request, user: CurrentUser, db: Db
) -> AnyReferral:
    return referrals.get_referral(db, user, referral_id, request)


@referrals_router.post("/{referral_id}/consent")
def consent_to_referral(
    user: Patient, referral_id: uuid.UUID, body: ReferralConsent, request: Request, db: Db
) -> AnyReferral:
    """The patient consents and keeps some or none of the proposed documents (FR-048)."""
    return referrals.consent(db, user, referral_id, body, request)


@referrals_router.post("/{referral_id}/decline")
def decline_referral(
    user: Patient, referral_id: uuid.UUID, request: Request, db: Db
) -> AnyReferral:
    return referrals.decline(db, user, referral_id, request)


@referrals_router.post("/{referral_id}/end")
def end_referral(user: Patient, referral_id: uuid.UUID, request: Request, db: Db) -> AnyReferral:
    """End rehabilitation (FR-056a): cancels an accepted referral; the physiotherapist
    loses access at once. Doctors' consent scopes do not change."""
    return referrals.end(db, user, referral_id, request)


@referrals_router.post("/{referral_id}/cancel")
def cancel_referral(user: Doctor, referral_id: uuid.UUID, request: Request, db: Db) -> AnyReferral:
    """Only the referring doctor, before acceptance (FR-048)."""
    return referrals.cancel(db, user, referral_id, request)


@referrals_router.post("/{referral_id}/accept")
def accept_referral(user: Physio, referral_id: uuid.UUID, request: Request, db: Db) -> AnyReferral:
    return referrals.accept(db, user, referral_id, request)


@referrals_router.post("/{referral_id}/reject")
def reject_referral(
    user: Physio, referral_id: uuid.UUID, body: ReferralReject, request: Request, db: Db
) -> AnyReferral:
    return referrals.reject(db, user, referral_id, body, request)


@referrals_router.get("/{referral_id}/documents/{document_id}/download", response_class=Response)
def download_shared_document(
    user: Physio,
    referral_id: uuid.UUID,
    document_id: uuid.UUID,
    request: Request,
    db: Db,
    storage: Storage,
) -> Response:
    """A document the patient shared with this referral, while it is accepted (FR-050)."""
    data, headers = referrals.download_shared_document(
        db, storage, user, referral_id, document_id, request
    )
    return Response(content=data, headers=headers)


# --- plan and exercises ------------------------------------------------------------------


@referrals_router.post("/{referral_id}/plan", status_code=201)
def create_plan(
    user: Physio, referral_id: uuid.UUID, body: PlanCreate, request: Request, db: Db
) -> PlanOut:
    return plans.create_plan(db, user, referral_id, body, request)


@referrals_router.get("/{referral_id}/plan")
def get_plan(referral_id: uuid.UUID, request: Request, user: CurrentUser, db: Db) -> PlanOut:
    return plans.get_plan(db, user, referral_id, request)


@referrals_router.patch("/{referral_id}/plan")
def update_plan(
    user: Physio, referral_id: uuid.UUID, body: PlanUpdate, request: Request, db: Db
) -> PlanOut:
    return plans.update_plan(db, user, referral_id, body, request)


@referrals_router.post("/{referral_id}/plan/complete")
def complete_plan(
    user: Physio, referral_id: uuid.UUID, body: PlanComplete, request: Request, db: Db
) -> PlanOut:
    """Completes the plan and the referral and revokes the document shares (FR-056)."""
    return plans.complete_plan(db, user, referral_id, body, request)


@referrals_router.post("/{referral_id}/plan/exercises", status_code=201)
def add_exercise(
    user: Physio, referral_id: uuid.UUID, body: ExerciseCreate, request: Request, db: Db
) -> ExerciseOut:
    return plans.add_exercise(db, user, referral_id, body, request)


@referrals_router.patch("/{referral_id}/plan/exercises/{exercise_id}")
def update_exercise(
    user: Physio,
    referral_id: uuid.UUID,
    exercise_id: uuid.UUID,
    body: ExerciseUpdate,
    request: Request,
    db: Db,
) -> ExerciseOut:
    """Starts a new version: past occurrences and answers keep the old one."""
    return plans.update_exercise(db, user, referral_id, exercise_id, body, request)


@referrals_router.post("/{referral_id}/plan/exercises/{exercise_id}/end")
def end_exercise(
    user: Physio, referral_id: uuid.UUID, exercise_id: uuid.UUID, request: Request, db: Db
) -> ExerciseOut:
    return plans.end_exercise(db, user, referral_id, exercise_id, request)


@referrals_router.get("/{referral_id}/plan/occurrences")
def list_occurrences(
    referral_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    db: Db,
    days: Annotated[int, Query(ge=1, le=answers.MAX_DAYS)] = 1,
) -> OccurrenceList:
    """The plan's exercise occurrences with answers, pain and difficulty, for the last
    `days` days (1 = today)."""
    return answers.list_occurrences(db, user, referral_id, days, request)


# --- reports -------------------------------------------------------------------------------


@referrals_router.get("/{referral_id}/reports")
def list_reports(referral_id: uuid.UUID, request: Request, user: CurrentUser, db: Db) -> ReportList:
    return reports.list_reports(db, user, referral_id, request)


@referrals_router.post("/{referral_id}/reports", status_code=201)
def create_report(
    user: Physio, referral_id: uuid.UUID, body: ReportCreate, request: Request, db: Db
) -> ReportOut:
    return reports.create_report(db, user, referral_id, body, request)


@referrals_router.post("/{referral_id}/reports/{report_id}/versions", status_code=201)
def add_report_version(
    user: Physio,
    referral_id: uuid.UUID,
    report_id: uuid.UUID,
    body: ReportCreateText,
    request: Request,
    db: Db,
) -> ReportOut:
    """A change to a report is a new version; earlier versions stay (ADR-030)."""
    return reports.add_version(db, user, referral_id, report_id, body, request)


@referrals_router.get("/{referral_id}/reports/{report_id}/versions")
def report_history(
    referral_id: uuid.UUID, report_id: uuid.UUID, request: Request, user: CurrentUser, db: Db
) -> ReportHistory:
    return reports.report_history(db, user, referral_id, report_id, request)


@referrals_router.post("/{referral_id}/reports/{report_id}/comments", status_code=201)
def add_comment(
    user: Doctor,
    referral_id: uuid.UUID,
    report_id: uuid.UUID,
    body: CommentCreate,
    request: Request,
    db: Db,
) -> CommentOut:
    """Only the referring doctor (FR-055)."""
    return reports.add_comment(db, user, referral_id, report_id, body, request)


# --- answers -------------------------------------------------------------------------------


@exercise_adherence_router.post("/exercises", status_code=201)
def answer_exercise(
    user: Patient, body: ExerciseAnswerCreate, request: Request, response: Response, db: Db
) -> ExerciseAnswerOut:
    """Done / Not done for one occurrence, with pain and difficulty only for Done. A
    repeated client_operation_id returns the saved answer with 200 (FR-037 as for
    medications)."""
    answer, created = answers.record_answer(db, user, body, request)
    if not created:
        response.status_code = 200
    return answer


# --- the patient's own upcoming exercises (M12, ADR-038) ----------------------------------


@me_exercises_router.get("/exercise-occurrences")
def my_exercise_occurrences(
    user: Patient,
    db: Db,
    start: Annotated[AwareDatetime, Query(alias="from", description="Inclusive, with offset")],
    end: Annotated[AwareDatetime, Query(alias="to", description="Exclusive, at most 31 days on")],
) -> MyExerciseOccurrences:
    """Your exercise occurrences in the range (active plans of accepted referrals), in
    time order. The phone schedules its exercise reminders from this list; their text
    never names the exercise."""
    return answers.my_occurrences(db, user, start, end)
