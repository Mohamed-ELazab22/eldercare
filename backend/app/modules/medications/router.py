"""/patients/{patient_id}/medications (FR-027, FR-028), /personal-reminders (FR-029) and
/patients/{patient_id}/personal-reminders (FR-030), /me/occurrences (FR-032, FR-035),
/adherence/medications (FR-034, FR-037) and /patients/{patient_id}/adherence (FR-036).

Every route runs the central access policy first: the patient reaches their own data; a
doctor needs an active relationship and the `medications` scope (FR-014). Only doctors
create, edit or stop medications (BR-005); whether this doctor may change this one
medication (BR-016) is decided in the service. On routes for one role only, the role is
checked first: `user` must stay before `patient_id` in those functions.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.core.access import CurrentUser, patient_access, require_roles
from app.core.database import get_db
from app.core.roles import Role
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.medications import (
    adherence,
    doctor_medications,
    occurrence_listing,
    personal_reminders,
)
from app.modules.medications.schemas import (
    AdherenceSummary,
    AnswerCreate,
    AnswerOut,
    MedicationCreate,
    MedicationLink,
    MedicationList,
    MedicationOut,
    MedicationStop,
    MedicationUpdate,
    OccurrenceList,
    ReminderCreate,
    ReminderList,
    ReminderOut,
    ReminderUpdate,
)

Db = Annotated[Session, Depends(get_db)]
Doctor = Annotated[User, Depends(require_roles(Role.DOCTOR))]
Patient = Annotated[User, Depends(require_roles(Role.PATIENT))]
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
    """Only a doctor with the medications scope, with a safety check decided "proceeded"
    (FR-039). A catalog product makes it `mapped`; free text stays `unmapped`."""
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


@router.post("/medications/{medication_id}/link-product")
def link_product(
    user: Doctor,
    patient_id: WriteMedications,
    medication_id: uuid.UUID,
    body: MedicationLink,
    db: Db,
) -> MedicationOut:
    """Only the prescribing doctor, once, for an unmapped (free-text) medication, with a
    safety check run for it (POST /safety-checks with medication_id)."""
    return doctor_medications.link_product(db, user, patient_id, medication_id, body)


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


@router.get("/personal-reminders")
def list_shared_reminders(user: Doctor, patient_id: ReadMedications, db: Db) -> ReminderList:
    """The reminders this patient chose to share, labelled "patient-reported, unverified".
    A doctor with the medications scope only; the patient uses /personal-reminders."""
    return personal_reminders.list_shared_reminders(db, user, patient_id)


# --- the patient's own reminders: no patient id in the address, always the caller's own ---

reminders_router = APIRouter(prefix="/personal-reminders", tags=["medications"])


@reminders_router.get("")
def list_own_reminders(user: Patient, db: Db) -> ReminderList:
    """Your reminders (not prescriptions), newest first. Deleted ones are not listed."""
    return personal_reminders.list_own_reminders(db, user)


@reminders_router.post("", status_code=201)
def add_reminder(user: Patient, body: ReminderCreate, db: Db) -> ReminderOut:
    """A reminder for your own tracking. It is never a prescription."""
    return personal_reminders.add_reminder(db, user, body)


@reminders_router.patch("/{reminder_id}")
def edit_reminder(
    user: Patient, reminder_id: uuid.UUID, body: ReminderUpdate, db: Db
) -> ReminderOut:
    """Change the name, note, schedule or sharing. A schedule change applies from now on."""
    return personal_reminders.edit_reminder(db, user, reminder_id, body)


@reminders_router.delete("/{reminder_id}", status_code=204)
def delete_reminder(user: Patient, reminder_id: uuid.UUID, db: Db) -> Response:
    """Removes the reminder and its future reminders; answers already given are kept."""
    personal_reminders.delete_reminder(db, user, reminder_id)
    return Response(status_code=204)


# --- the patient's occurrences ----------------------------------------------------------

me_router = APIRouter(prefix="/me", tags=["medications"])


@me_router.get("/occurrences")
def my_occurrences(
    user: Patient,
    db: Db,
    start: Annotated[AwareDatetime, Query(alias="from", description="Inclusive, with offset")],
    end: Annotated[AwareDatetime, Query(alias="to", description="Exclusive, at most 31 days on")],
) -> OccurrenceList:
    """Your medication and reminder occurrences in the range, in time order, each with its
    status and answer window. The phone schedules its reminders from this list."""
    return occurrence_listing.my_occurrences(db, user, start, end)


# --- adherence --------------------------------------------------------------------------


@router.get("/adherence")
def adherence_summary(
    patient_id: ReadMedications,
    user: CurrentUser,
    db: Db,
    days: Annotated[int, Query(description="7 or 30")] = 7,
) -> AdherenceSummary:
    """Taken, Skipped and Not Recorded for the last 7 or 30 days, kept separate. Not
    Recorded means no answer was given in the app, never "missed". Doctors see shared
    personal reminders only, labelled unverified."""
    return adherence.adherence_summary(db, user, patient_id, days)


adherence_router = APIRouter(prefix="/adherence", tags=["medications"])


@adherence_router.post(
    "/medications",
    status_code=201,
    responses={200: {"description": "The same request again: the saved answer, unchanged."}},
)
def record_answer(user: Patient, body: AnswerCreate, db: Db, response: Response) -> AnswerOut:
    """Taken or Skipped for one occurrence, from 1 hour before until 24 hours after its
    time. An answer is final: a different second answer gets 409 with the saved one."""
    answer, created = adherence.record_answer(db, user, body)
    if not created:
        response.status_code = 200
    return answer
