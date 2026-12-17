"""Medical documents (FR-024, FR-025, NFR-006, BR-014, BR-015). Files are tiny synthetic
samples and go to a temporary folder (see the `storage` fixture)."""

import logging
import uuid

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.modules.care.models import ConsentRecord
from app.modules.records import documents
from app.modules.records.models import MAX_DOCUMENT_BYTES, MedicalDocument
from tests.conftest import audit_events, auth_header, denials

PDF = b"%PDF-1.4\n% synthetic test document\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


@pytest.fixture
def upload(care):
    def _upload(who=None, data=PDF, title="Lab report", filename="x.pdf", mime="application/pdf"):
        return care.call(
            who or care.patient,
            "POST",
            "/documents",
            data={"title": title},
            files={"file": (filename, data, mime)},
        )

    return _upload


def _stored(storage_root) -> list[str]:
    return [path.name for path in storage_root.iterdir()] if storage_root.exists() else []


def _url(document: dict, action: str = "") -> str:
    return f"/api/v1/documents/{document['id']}{action}"


@pytest.mark.parametrize(
    ("data", "mime", "extension"),
    [(PDF, "application/pdf", "pdf"), (PNG, "image/png", "png"), (JPEG, "image/jpeg", "jpg")],
)
def test_upload_list_download(care, upload, storage_root, data, mime, extension):
    # The claimed name and type are deliberately wrong: only the content counts.
    created = upload(data=data, title="تحليل دم", filename="whatever.bin", mime="text/plain")
    assert created.status_code == 201, created.text
    document = created.json()
    assert document["mime_type"] == mime
    assert document["size_bytes"] == len(data)
    assert document["recorder"]["role"] == "patient"
    assert "storage_key" not in document

    listed = care.call(care.patient, "GET", "/documents").json()["items"]
    assert listed == [document]
    [key] = _stored(storage_root)
    assert key not in created.text

    response = care.call(care.doctor, "GET", _url(document, "/download"))
    assert response.status_code == 200
    assert response.content == data
    assert response.headers["content-type"] == mime
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "private, no-store"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment; filename*=UTF-8''")
    assert disposition.endswith(f".{extension}")


@pytest.mark.parametrize(
    "data",
    [
        b"MZ\x90\x00" + b"\x00" * 64,  # a Windows program renamed to report.pdf (AC-03)
        b"<html><script>alert(1)</script></html>",
        b"GIF89a" + b"\x00" * 32,  # a real image, but not an accepted type
        b"PK\x03\x04" + b"\x00" * 32,
        b"just text",
        b"text first %PDF-1.4",
    ],
)
def test_content_decides_the_type_not_the_name(upload, storage_root, data):
    response = upload(data=data, filename="report.pdf", mime="application/pdf")
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_file_type"
    assert _stored(storage_root) == []


def test_empty_file_is_rejected(upload):
    response = upload(data=b"")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "file_empty"


def test_exactly_10_mb_is_accepted_and_one_byte_more_is_not(upload, storage_root):
    largest = PDF + b"\x00" * (MAX_DOCUMENT_BYTES - len(PDF))
    assert upload(data=largest).status_code == 201

    response = upload(data=largest + b"\x00")
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"
    assert len(_stored(storage_root)) == 1


def test_far_too_large_body_is_refused_before_login_is_checked(client, care):
    """The guard works on the announced size, before the body or the user is looked at."""
    url = f"/api/v1/patients/{care.patient.user.id}/documents"
    response = client.post(url, files={"file": ("x.pdf", b"\x00" * (11 * 1024 * 1024))})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


@pytest.mark.parametrize(
    ("path", "content_type"),
    [("/documents", "multipart/form-data; boundary=b"), ("/vitals", "application/json")],
)
def test_body_without_announced_size_is_counted_while_it_arrives(client, care, path, content_type):
    def chunks():  # a generator has no known length, so no Content-Length is sent
        yield b'--b\r\nContent-Disposition: form-data; name="file"; filename="x"\r\n\r\n'
        for _ in range(12):
            yield b"\x00" * (1024 * 1024)

    response = client.post(
        f"/api/v1/patients/{care.patient.user.id}{path}",
        content=chunks(),
        headers={**auth_header(care.patient.access_token), "Content-Type": content_type},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


@pytest.mark.parametrize("title", ["", "   ", "x" * 121, "bad\x00title"])
def test_invalid_titles_are_rejected(upload, storage_root, title):
    assert upload(title=title).status_code == 422
    assert _stored(storage_root) == []


def test_document_limit_per_patient(upload, storage_root, monkeypatch):
    monkeypatch.setattr(documents, "MAX_DOCUMENTS_PER_PATIENT", 2)
    assert [upload().status_code for _ in range(2)] == [201, 201]

    response = upload()
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "document_limit_reached"
    assert len(_stored(storage_root)) == 2


def test_the_limit_is_50():
    assert documents.MAX_DOCUMENTS_PER_PATIENT == 50


def test_failed_save_removes_the_file(upload, storage_root, monkeypatch):
    def failing_commit(self):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(Session, "commit", failing_commit)
    assert upload().status_code == 500
    assert _stored(storage_root) == []


# --- who may read ---------------------------------------------------------------------


def _revoke_documents(db_session, relationship_id):
    db_session.execute(
        update(ConsentRecord)
        .where(ConsentRecord.relationship_id == relationship_id, ConsentRecord.scope == "documents")
        .values(revoked_at=func.now())
    )


def test_doctor_without_documents_scope_gets_403(care, upload, db_session, audit_session):
    """The AC-03 demo: every other scope is still granted."""
    document = upload().json()
    _revoke_documents(db_session, care.relationship.id)

    response = care.call(care.doctor, "GET", _url(document, "/download"))

    assert response.status_code == 403
    assert PDF not in response.content
    [row] = denials(audit_session, care.doctor.user.id)
    assert row.details["reason"] == "scope_not_granted"
    assert row.details["scope"] == "documents"
    assert row.details["route"] == "/api/v1/documents/{document_id}/download"
    assert care.call(care.doctor, "GET", "/documents").status_code == 403
    assert upload(who=care.doctor).status_code == 403


def test_unknown_document_looks_like_someone_elses(care, upload, create_doctor):
    document = upload().json()
    stranger = create_doctor()
    existing = care.call(stranger, "GET", _url(document, "/download"))
    unknown = care.call(stranger, "GET", f"/api/v1/documents/{uuid.uuid4()}/download")
    assert (existing.status_code, existing.json()) == (unknown.status_code, unknown.json())
    assert existing.status_code == 403


def test_missing_file_gives_a_clear_error_and_no_download_row(
    care, upload, storage_root, db_session
):
    document = upload().json()
    for path in storage_root.iterdir():
        path.unlink()

    response = care.call(care.patient, "GET", _url(document, "/download"))

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "file_unavailable"
    assert (
        audit_events(db_session, action="document.downloaded", actor_id=care.patient.user.id) == []
    )


# --- delete (BR-014) ------------------------------------------------------------------


@pytest.mark.parametrize("uploader", ["patient", "doctor"])
def test_uploader_deletes_row_and_file_for_good(care, upload, storage_root, db_session, uploader):
    who = getattr(care, uploader)
    document = upload(who=who, title="Wrong patient").json()

    assert care.call(who, "DELETE", _url(document)).status_code == 204

    assert _stored(storage_root) == []
    query = select(MedicalDocument).where(MedicalDocument.id == uuid.UUID(document["id"]))
    assert db_session.scalars(query).all() == []
    assert care.call(who, "GET", _url(document, "/download")).status_code == 403
    [row] = audit_events(db_session, resource_id=uuid.UUID(document["id"]), action="record.deleted")
    assert row.actor_id == who.user.id
    # The title is content too: it must not survive in the audit log.
    assert row.details == {"patient_id": str(care.patient.user.id)}


def test_nobody_deletes_someone_elses_upload(care, upload, storage_root):
    by_patient, by_doctor = upload().json(), upload(who=care.doctor).json()
    for who, document in (
        (care.doctor, by_patient),
        (care.other_doctor, by_doctor),
        (care.patient, by_doctor),
    ):
        response = care.call(who, "DELETE", _url(document))
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "not_recorder"
    assert len(_stored(storage_root)) == 2


def test_doctor_cannot_delete_own_upload_without_documents_access(
    care, upload, storage_root, db_session
):
    document = upload(who=care.doctor).json()
    _revoke_documents(db_session, care.relationship.id)

    response = care.call(care.doctor, "DELETE", _url(document))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert len(_stored(storage_root)) == 1


def test_failed_file_removal_is_logged_without_content(care, upload, storage, caplog, monkeypatch):
    document = upload(title="Secret title").json()

    def locked(key):
        raise PermissionError("file in use")

    monkeypatch.setattr(storage, "delete", locked)
    with caplog.at_level(logging.ERROR):
        assert care.call(care.patient, "DELETE", _url(document)).status_code == 204

    assert document["id"] in caplog.text
    assert "Secret title" not in caplog.text
    assert care.call(care.patient, "GET", "/documents").json()["items"] == []


# --- audit (BR-015) -------------------------------------------------------------------


def test_downloads_and_doctor_lists_are_audited(care, upload, db_session):
    document = upload().json()
    care.call(care.patient, "GET", "/documents")
    care.call(care.doctor, "GET", "/documents")
    care.call(care.patient, "GET", _url(document, "/download"))
    care.call(care.doctor, "GET", _url(document, "/download"))

    [viewed] = audit_events(db_session, action="record.viewed", resource_id=care.patient.user.id)
    assert viewed.actor_id == care.doctor.user.id
    assert viewed.details == {"section": "medical_documents"}
    downloads = audit_events(
        db_session, action="document.downloaded", resource_id=uuid.UUID(document["id"])
    )
    assert {row.actor_id for row in downloads} == {care.patient.user.id, care.doctor.user.id}
