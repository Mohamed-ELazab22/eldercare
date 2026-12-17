"""Medical history, diagnoses and allergies (FR-019–FR-021). Entries are added and
corrected, never deleted (BR-014). The router checks access and, for diagnoses and
allergies, that only doctors write."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.models import User
from app.modules.records.common import (
    apply_changes,
    audit_read,
    ensure_not_future,
    own_entry,
    save_new,
    to_out,
)
from app.modules.records.models import Allergy, Diagnosis, MedicalHistoryEntry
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
)


def _list(db: Session, user: User, patient_id: uuid.UUID, model, schema, *order) -> list:
    rows = db.scalars(
        select(model).where(model.patient_id == patient_id).order_by(*order, model.id)
    ).all()
    items = to_out(db, schema, rows)
    audit_read(db, user, patient_id, model)
    return items


# --- medical history ----------------------------------------------------------------


def list_history(db: Session, user: User, patient_id: uuid.UUID) -> HistoryList:
    order = MedicalHistoryEntry.created_at.desc()
    return HistoryList(items=_list(db, user, patient_id, MedicalHistoryEntry, HistoryOut, order))


def add_history(db: Session, user: User, patient_id: uuid.UUID, data: HistoryCreate) -> HistoryOut:
    ensure_not_future(db, patient_id, data.onset_date)
    entry = MedicalHistoryEntry(
        patient_id=patient_id,
        recorded_by_id=user.id,
        recorder_role=user.role,
        **data.model_dump(),
    )
    return save_new(db, user, entry, HistoryOut)


def edit_history(
    db: Session, user: User, patient_id: uuid.UUID, entry_id: uuid.UUID, data: HistoryUpdate
) -> HistoryOut:
    entry = own_entry(db, user, MedicalHistoryEntry, patient_id, entry_id)
    ensure_not_future(db, patient_id, data.onset_date)
    apply_changes(db, user, entry, data.model_dump(exclude_unset=True))
    return to_out(db, HistoryOut, [entry])[0]


# --- diagnoses ----------------------------------------------------------------------


def list_diagnoses(db: Session, user: User, patient_id: uuid.UUID) -> DiagnosisList:
    order = (Diagnosis.diagnosed_on.desc(), Diagnosis.created_at.desc())
    return DiagnosisList(items=_list(db, user, patient_id, Diagnosis, DiagnosisOut, *order))


def add_diagnosis(
    db: Session, user: User, patient_id: uuid.UUID, data: DiagnosisCreate
) -> DiagnosisOut:
    ensure_not_future(db, patient_id, data.diagnosed_on)
    entry = Diagnosis(patient_id=patient_id, doctor_id=user.id, **data.model_dump())
    return save_new(db, user, entry, DiagnosisOut)


def edit_diagnosis(
    db: Session, user: User, patient_id: uuid.UUID, entry_id: uuid.UUID, data: DiagnosisUpdate
) -> DiagnosisOut:
    entry = own_entry(db, user, Diagnosis, patient_id, entry_id)
    ensure_not_future(db, patient_id, data.diagnosed_on)
    apply_changes(db, user, entry, data.model_dump(exclude_unset=True))
    return to_out(db, DiagnosisOut, [entry])[0]


# --- allergies ----------------------------------------------------------------------


def list_allergies(db: Session, user: User, patient_id: uuid.UUID) -> AllergyList:
    order = Allergy.created_at.desc()
    return AllergyList(items=_list(db, user, patient_id, Allergy, AllergyOut, order))


def add_allergy(db: Session, user: User, patient_id: uuid.UUID, data: AllergyCreate) -> AllergyOut:
    entry = Allergy(patient_id=patient_id, doctor_id=user.id, **data.model_dump())
    return save_new(db, user, entry, AllergyOut)


def edit_allergy(
    db: Session, user: User, patient_id: uuid.UUID, entry_id: uuid.UUID, data: AllergyUpdate
) -> AllergyOut:
    entry = own_entry(db, user, Allergy, patient_id, entry_id)
    apply_changes(db, user, entry, data.model_dump(exclude_unset=True))
    return to_out(db, AllergyOut, [entry])[0]
