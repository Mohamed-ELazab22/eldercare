"""/patients/{patient_id}/history, /diagnoses, /allergies, /vitals and /documents, and
/documents/{document_id} (FR-019–FR-025).

Every route runs the central access policy first. Reading and writing need the same
relationship and consent scope; whether the user may change one particular entry is
decided in the service (BR-013). On routes for one role only, the role is checked first:
`user` must stay before `patient_id` in those functions.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session

from app.adapters.storage import StorageService, get_storage
from app.core.access import CurrentUser, patient_access, require_roles
from app.core.database import get_db
from app.core.roles import Role
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.records import documents, entries, vitals
from app.modules.records.models import MAX_DOCUMENT_BYTES
from app.modules.records.schemas import (
    AllergyCreate,
    AllergyList,
    AllergyOut,
    AllergyUpdate,
    DiagnosisCreate,
    DiagnosisList,
    DiagnosisOut,
    DiagnosisUpdate,
    DocumentList,
    DocumentOut,
    DocumentTitle,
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
Storage = Annotated[StorageService, Depends(get_storage)]
Doctor = Annotated[User, Depends(require_roles(Role.DOCTOR))]
Patient = Annotated[User, Depends(require_roles(Role.PATIENT))]
ReadRecords = Annotated[uuid.UUID, Depends(patient_access(Scope.MEDICAL_RECORDS, "read"))]
WriteRecords = Annotated[uuid.UUID, Depends(patient_access(Scope.MEDICAL_RECORDS, "write"))]
ReadDocuments = Annotated[uuid.UUID, Depends(patient_access(Scope.DOCUMENTS, "read"))]
WriteDocuments = Annotated[uuid.UUID, Depends(patient_access(Scope.DOCUMENTS, "write"))]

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


# --- documents: their own consent scope -------------------------------------------------


@router.get("/documents")
def list_documents(patient_id: ReadDocuments, user: CurrentUser, db: Db) -> DocumentList:
    """Document titles and types, newest first (the files are downloaded one by one)."""
    return documents.list_documents(db, user, patient_id)


@router.post("/documents", status_code=201)
def upload_document(
    patient_id: WriteDocuments,
    title: Annotated[DocumentTitle, Form()],
    file: UploadFile,
    user: CurrentUser,
    db: Db,
    storage: Storage,
) -> DocumentOut:
    """PDF, JPEG or PNG, at most 10 MB and 50 documents per patient. The type is decided
    from the file's content; its name and claimed type are ignored."""
    data = file.file.read(MAX_DOCUMENT_BYTES + 1)  # one byte more shows it is too large
    return documents.upload_document(db, storage, user, patient_id, title, data)


# The address has no patient id, so the service runs the access policy after finding out
# whose document it is.
documents_router = APIRouter(prefix="/documents", tags=["medical records"])


@documents_router.get("/{document_id}/download", response_class=Response)
def download_document(
    document_id: uuid.UUID, request: Request, user: CurrentUser, db: Db, storage: Storage
) -> Response:
    """The file itself: for the patient, or a doctor with the documents scope."""
    data, headers = documents.download_document(db, storage, user, document_id, request)
    return Response(content=data, headers=headers)


@documents_router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: uuid.UUID, request: Request, user: CurrentUser, db: Db, storage: Storage
) -> Response:
    """Permanently delete a document you uploaded (BR-014). A doctor also needs the
    documents scope at that moment."""
    documents.delete_document(db, storage, user, document_id, request)
    return Response(status_code=204)
