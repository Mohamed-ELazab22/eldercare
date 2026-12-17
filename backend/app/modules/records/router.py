"""/patients/{patient_id}/history, /diagnoses, /allergies and /vitals (FR-019–FR-023).

Every route runs the central access policy first. Reading and writing need the same
relationship and consent scope; whether the user may change one particular entry is
decided in the service (BR-013). On routes for one role only, the role is checked first:
`user` must stay before `patient_id` in those functions.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.access import CurrentUser, patient_access, require_roles
from app.core.database import get_db
from app.core.roles import Role
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.records import entries, vitals
from app.modules.records.schemas import (
    AllergyCreate,
    AllergyList,
    AllergyOut,
    AllergyUpdate,
    DiagnosisCreate,
    DiagnosisList,
    DiagnosisOut,
    DiagnosisUpdate,
    HistoryCreate,
    HistoryList,
    HistoryOut,
    HistoryUpdate,
    VitalCreate,
    VitalList,
    VitalOut,
    VitalType,
    VitalUpdate,
)

Db = Annotated[Session, Depends(get_db)]
Doctor = Annotated[User, Depends(require_roles(Role.DOCTOR))]
Patient = Annotated[User, Depends(require_roles(Role.PATIENT))]
ReadRecords = Annotated[uuid.UUID, Depends(patient_access(Scope.MEDICAL_RECORDS, "read"))]
WriteRecords = Annotated[uuid.UUID, Depends(patient_access(Scope.MEDICAL_RECORDS, "write"))]

router = APIRouter(prefix="/patients/{patient_id}", tags=["medical records"])


@router.get("/history")
def list_history(patient_id: ReadRecords, user: CurrentUser, db: Db) -> HistoryList:
    """Medical history, newest first. Each entry says who recorded it."""
    return entries.list_history(db, user, patient_id)


@router.post("/history", status_code=201)
def add_history(
    patient_id: WriteRecords, body: HistoryCreate, user: CurrentUser, db: Db
) -> HistoryOut:
    """The patient, or a doctor with the medical_records scope."""
    return entries.add_history(db, user, patient_id, body)


@router.patch("/history/{entry_id}")
def edit_history(
    patient_id: WriteRecords, entry_id: uuid.UUID, body: HistoryUpdate, user: CurrentUser, db: Db
) -> HistoryOut:
    """Only the person who recorded the entry."""
    return entries.edit_history(db, user, patient_id, entry_id, body)


@router.get("/diagnoses")
def list_diagnoses(patient_id: ReadRecords, user: CurrentUser, db: Db) -> DiagnosisList:
    """Diagnoses, latest diagnosis date first."""
    return entries.list_diagnoses(db, user, patient_id)


@router.post("/diagnoses", status_code=201)
def add_diagnosis(
    user: Doctor, patient_id: WriteRecords, body: DiagnosisCreate, db: Db
) -> DiagnosisOut:
    """Only a doctor with the medical_records scope."""
    return entries.add_diagnosis(db, user, patient_id, body)


@router.patch("/diagnoses/{entry_id}")
def edit_diagnosis(
    user: Doctor, patient_id: WriteRecords, entry_id: uuid.UUID, body: DiagnosisUpdate, db: Db
) -> DiagnosisOut:
    """Only the doctor who recorded the diagnosis."""
    return entries.edit_diagnosis(db, user, patient_id, entry_id, body)


@router.get("/allergies")
def list_allergies(patient_id: ReadRecords, user: CurrentUser, db: Db) -> AllergyList:
    """Allergies, newest first. For clinical review only: nothing is checked automatically
    against medications."""
    return entries.list_allergies(db, user, patient_id)


@router.post("/allergies", status_code=201)
def add_allergy(user: Doctor, patient_id: WriteRecords, body: AllergyCreate, db: Db) -> AllergyOut:
    """Only a doctor with the medical_records scope."""
    return entries.add_allergy(db, user, patient_id, body)


@router.patch("/allergies/{entry_id}")
def edit_allergy(
    user: Doctor, patient_id: WriteRecords, entry_id: uuid.UUID, body: AllergyUpdate, db: Db
) -> AllergyOut:
    """Only the doctor who recorded the allergy."""
    return entries.edit_allergy(db, user, patient_id, entry_id, body)


@router.get("/vitals")
def list_vitals(
    patient_id: ReadRecords,
    user: CurrentUser,
    db: Db,
    vital_type: VitalType | None = None,
    days: Annotated[int | None, Query(ge=1, le=90, description="Only the last N days")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> VitalList:
    """Vital signs, latest measurement first. The chart asks for one type and 7, 30 or 90
    days; without `days` the whole history is paged."""
    return vitals.list_vitals(db, user, patient_id, vital_type, days, limit, offset)


@router.post("/vitals", status_code=201)
def add_vital(patient_id: WriteRecords, body: VitalCreate, user: CurrentUser, db: Db) -> VitalOut:
    """The patient, or a doctor with the medical_records scope. Values outside the data-entry
    limits (SRS 6.7, not clinical limits) are rejected."""
    return vitals.add_vital(db, user, patient_id, body)


@router.patch("/vitals/{entry_id}")
def edit_vital(
    patient_id: WriteRecords, entry_id: uuid.UUID, body: VitalUpdate, user: CurrentUser, db: Db
) -> VitalOut:
    """Only the person who recorded it. The type cannot change."""
    return vitals.edit_vital(db, user, patient_id, entry_id, body)


@router.delete("/vitals/{entry_id}", status_code=204)
def delete_vital(user: Patient, patient_id: WriteRecords, entry_id: uuid.UUID, db: Db) -> Response:
    """Permanently delete a vital sign the patient recorded (BR-014)."""
    vitals.delete_vital(db, user, patient_id, entry_id)
    return Response(status_code=204)
