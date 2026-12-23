"""Medical documents (FR-024, FR-025, NFR-006, BR-014).

The database row holds the metadata; the file is in private storage. The two are kept in
step like this:
- upload: the file is written first, then the row is committed; if the commit fails the
  file is removed, so a row never points to a file that was not saved;
- delete: the row is committed away first, then the file is removed, so nobody can see a
  document that is half deleted. If removing the file fails, the error is logged.
"""

import logging
import uuid
from urllib.parse import quote

import filetype
from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adapters.storage import StorageService, StoredFileMissing
from app.core.access import deny, require_access
from app.core.errors import ApiError
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.profiles.models import PatientProfile
from app.modules.records.common import audit_change, audit_read, ensure_recorder, to_out
from app.modules.records.models import MAX_DOCUMENT_BYTES, MedicalDocument
from app.modules.records.schemas import DocumentList, DocumentOut

logger = logging.getLogger(__name__)

MAX_DOCUMENTS_PER_PATIENT = 50
EXTENSIONS = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png"}


def checked_mime_type(data: bytes) -> str:
    """Check the size and decide the type from the first bytes of the content. The file
    name and the type the client claims are ignored: anyone can rename a program to
    "report.pdf". This is not a virus scan."""
    if not data:
        raise ApiError(422, "file_empty", "The file is empty.")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise ApiError(413, "file_too_large", "The file is too large. The limit is 10 MB.")
    kind = filetype.guess(data)
    if kind is None or kind.mime not in EXTENSIONS:
        raise ApiError(415, "unsupported_file_type", "Only PDF, JPEG and PNG files are accepted.")
    return kind.mime


def list_documents(db: Session, user: User, patient_id: uuid.UUID) -> DocumentList:
    rows = db.scalars(
        select(MedicalDocument)
        .where(MedicalDocument.patient_id == patient_id)
        .order_by(MedicalDocument.created_at.desc(), MedicalDocument.id)
    ).all()
    result = DocumentList(items=to_out(db, DocumentOut, rows))
    audit_read(db, user, patient_id, MedicalDocument)
    return result


def upload_document(
    db: Session,
    storage: StorageService,
    user: User,
    patient_id: uuid.UUID,
    title: str,
    data: bytes,
) -> DocumentOut:
    mime_type = checked_mime_type(data)

    # Lock the patient's row while counting, so two uploads at the same moment cannot both
    # see 49 documents and end up with 51.
    db.scalar(
        select(PatientProfile.user_id).where(PatientProfile.user_id == patient_id).with_for_update()
    )
    count = db.scalar(
        select(func.count())
        .select_from(MedicalDocument)
        .where(MedicalDocument.patient_id == patient_id)
    )
    if count >= MAX_DOCUMENTS_PER_PATIENT:
        raise ApiError(
            409,
            "document_limit_reached",
            "This patient already has the maximum number of documents.",
            {"max": MAX_DOCUMENTS_PER_PATIENT},
        )

    document = MedicalDocument(
        id=uuid.uuid4(),
        patient_id=patient_id,
        uploaded_by_id=user.id,
        title=title,
        mime_type=mime_type,
        size_bytes=len(data),
        storage_key=storage.save(data),
    )
    try:
        db.add(document)
        audit_change(db, user, "record.created", document)
        db.commit()
    except Exception:
        _remove_file(storage, document.id, document.storage_key)
        raise
    return to_out(db, DocumentOut, [document])[0]


def _accessible_document(
    db: Session, user: User, document_id: uuid.UUID, operation: str, request: Request
) -> MedicalDocument:
    """Load (and lock) a document, then run the access policy for its patient. The URL has
    no patient id, so the policy can only run here. An unknown id gets the same 403 as
    someone else's document, so ids cannot be probed."""
    document = db.scalar(
        select(MedicalDocument).where(MedicalDocument.id == document_id).with_for_update()
    )
    if document is None:
        raise deny(
            user,
            "unknown_document",
            resource_type=MedicalDocument.__tablename__,
            resource_id=document_id,
            details={"operation": operation, "scope": Scope.DOCUMENTS},
        )
    require_access(db, user, document.patient_id, Scope.DOCUMENTS, operation, request)
    return document


def download_document(
    db: Session, storage: StorageService, user: User, document_id: uuid.UUID, request: Request
) -> tuple[bytes, dict[str, str]]:
    """Return the file and its response headers. Every download is audited, also the
    patient's own; if the audit row cannot be saved, nothing is sent."""
    document = _accessible_document(db, user, document_id, "read", request)
    return file_for_download(db, storage, user, document)


def file_for_download(
    db: Session, storage: StorageService, user: User, document: MedicalDocument
) -> tuple[bytes, dict[str, str]]:
    """Read the file, audit the download and build the headers, for a caller whose access
    has already been checked (also used for documents shared through a referral, M6)."""
    try:
        data = storage.read(document.storage_key)
    except StoredFileMissing:
        logger.error("Stored file is missing for document %s", document.id)
        raise ApiError(500, "file_unavailable", "The file could not be read.") from None
    audit_change(db, user, "document.downloaded", document)
    db.commit()

    name = quote(document.title + EXTENSIONS[document.mime_type], safe="")
    return data, {
        "Content-Type": document.mime_type,
        "Content-Disposition": f"attachment; filename*=UTF-8''{name}",
        "X-Content-Type-Options": "nosniff",  # never let a client guess another type
        "Cache-Control": "private, no-store",
    }


def delete_document(
    db: Session, storage: StorageService, user: User, document_id: uuid.UUID, request: Request
) -> None:
    """Permanent (BR-014): only the uploader, and a doctor only while they still have the
    documents scope. An audit row without content is what remains."""
    document = _accessible_document(db, user, document_id, "write", request)
    ensure_recorder(user, document)
    key = document.storage_key
    audit_change(db, user, "record.deleted", document)
    db.delete(document)
    db.commit()
    _remove_file(storage, document_id, key)


def _remove_file(storage: StorageService, document_id: uuid.UUID, key: str) -> None:
    try:
        storage.delete(key)
    except OSError:
        # The random key is logged so a developer can remove the file; it says nothing
        # about the patient or the content.
        logger.error("Could not remove stored file %s of document %s", key, document_id)
