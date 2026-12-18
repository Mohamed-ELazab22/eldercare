"""/patients/{patient_id}/medications (FR-027, FR-028).

Every route runs the central access policy first: the patient reaches their own data; a
doctor needs an active relationship and the `medications` scope (FR-014). Only doctors
create, edit or stop medications (BR-005); whether this doctor may change this one
medication (BR-016) is decided in the service. On routes for one role only, the role is
checked first: `user` must stay before `patient_id` in those functions.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.access import CurrentUser, patient_access, require_roles
from app.core.database import get_db
from app.core.roles import Role
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.medications import doctor_medications
from app.modules.medications.schemas import (
    MedicationCreate,
    MedicationList,
    MedicationOut,
    MedicationStop,
    MedicationUpdate,
)

Db = Annotated[Session, Depends(get_db)]
Doctor = Annotated[User, Depends(require_roles(Role.DOCTOR))]
ReadMedications = Annotated[uuid.UUID, Depends(patient_access(Scope.MEDICATIONS, "read"))]
WriteMedications = Annotated[uuid.UUID, Depends(patient_access(Scope.MEDICATIONS, "write"))]

router = APIRouter(prefix="/patients/{patient_id}", tags=["medications"])


@router.get("/medications")
def list_medications(patient_id: ReadMedications, user: CurrentUser, db: Db) -> MedicationList:
    """Doctor-managed medications from every doctor, active first. `state` is
    "completed" once the end date has passed."""
    return doctor_medications.list_medications(db, user, patient_id)


@router.post("/medications", status_code=201)
def add_medication(
    user: Doctor, patient_id: WriteMedications, body: MedicationCreate, db: Db
) -> MedicationOut:
    """Only a doctor with the medications scope. Saved as `unmapped` until M5."""
    return doctor_medications.add_medication(db, user, patient_id, body)


@router.patch("/medications/{medication_id}")
def edit_medication(
    user: Doctor,
    patient_id: WriteMedications,
    medication_id: uuid.UUID,
    body: MedicationUpdate,
    db: Db,
) -> MedicationOut:
    """Only the prescribing doctor, while the medication is active (BR-016). A schedule
    change applies from now on; past occurrences and answers stay as they were."""
    return doctor_medications.edit_medication(db, user, patient_id, medication_id, body)


@router.post("/medications/{medication_id}/stop")
def stop_medication(
    user: Doctor,
    patient_id: WriteMedications,
    medication_id: uuid.UUID,
    body: MedicationStop,
    db: Db,
) -> MedicationOut:
    """Only the prescribing doctor. No reminders or occurrences after this moment."""
    return doctor_medications.stop_medication(db, user, patient_id, medication_id, body)
