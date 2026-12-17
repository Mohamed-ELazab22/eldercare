"""Medical history, diagnoses and allergies (FR-019–FR-021, BR-013–BR-015)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, update

from app.core import audit
from app.modules.care.models import ConsentRecord
from app.modules.profiles.models import PatientProfile
from app.modules.records import common
from tests.conftest import audit_events, denials

HISTORY = {"category": "surgery", "description": "Knee replacement", "onset_date": "2020-05-01"}
DIAGNOSIS = {"title": "Hypertension", "diagnosed_on": "2024-02-03", "notes": "Stage 1"}
ALLERGY = {"allergen": "Penicillin", "reaction": "Rash", "severity": "moderate"}
# (path, valid body, one change)
SECTIONS = [
    ("/history", HISTORY, {"description": "Left knee replacement"}),
    ("/diagnoses", DIAGNOSIS, {"title": "Essential hypertension"}),
    ("/allergies", ALLERGY, {"severity": "severe"}),
]
TABLES = {"/history": "medical_history", "/diagnoses": "diagnoses", "/allergies": "allergies"}


@pytest.mark.parametrize(("path", "body", "change"), SECTIONS)
def test_doctor_adds_and_edits_and_patient_reads(care, db_session, path, body, change):
    created = care.call(care.doctor, "POST", path, json=body)
    assert created.status_code == 201, created.text
    entry = created.json()
    assert {key: entry[key] for key in body} == body
    assert entry["recorder"] == {
        "user_id": str(care.doctor.user.id),
        "role": "doctor",
        "full_name": "Dr. One",
    }

    edited = care.call(care.doctor, "PATCH", f"{path}/{entry['id']}", json=change)
    assert edited.status_code == 200, edited.text
    assert {key: edited.json()[key] for key in body} == {**body, **change}
    assert edited.json()["recorder"] == entry["recorder"]

    listed = care.call(care.patient, "GET", path).json()["items"]
    assert [item["id"] for item in listed] == [entry["id"]]

    events = audit_events(db_session, resource_id=uuid.UUID(entry["id"]))
    assert {event.action for event in events} == {"record.created", "record.updated"}
    for event in events:
        assert event.actor_id == care.doctor.user.id
        assert event.resource_type == TABLES[path]
        # Exactly these details: no title, text or any other medical content.
        assert event.details == {"patient_id": str(care.patient.user.id)}


def test_patient_adds_own_history_labelled_as_patient(care):
    response = care.call(care.patient, "POST", "/history", json=HISTORY)
    assert response.status_code == 201
    assert response.json()["recorder"]["role"] == "patient"
    assert response.json()["recorder"]["full_name"] == "Patient One"


@pytest.mark.parametrize(("path", "body", "change"), SECTIONS)
def test_only_the_recorder_edits(care, audit_session, path, body, change):
    entry_id = care.call(care.doctor, "POST", path, json=body).json()["id"]

    response = care.call(care.other_doctor, "PATCH", f"{path}/{entry_id}", json=change)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "not_recorder"
    [row] = denials(audit_session, care.other_doctor.user.id)
    assert row.details["reason"] == "not_recorder"
    assert row.resource_id == uuid.UUID(entry_id)
    unchanged = care.call(care.patient, "GET", path).json()["items"][0]
    assert {key: unchanged[key] for key in body} == body


def test_patient_and_doctor_cannot_edit_each_others_history(care):
    by_patient = care.call(care.patient, "POST", "/history", json=HISTORY).json()["id"]
    by_doctor = care.call(care.doctor, "POST", "/history", json=HISTORY).json()["id"]
    change = {"description": "Changed"}

    assert care.call(care.doctor, "PATCH", f"/history/{by_patient}", json=change).status_code == 403
    assert care.call(care.patient, "PATCH", f"/history/{by_doctor}", json=change).status_code == 403


@pytest.mark.parametrize(("path", "body"), [("/diagnoses", DIAGNOSIS), ("/allergies", ALLERGY)])
def test_patient_cannot_write_doctor_only_records(care, audit_session, path, body):
    assert care.call(care.patient, "POST", path, json=body).status_code == 403
    [row] = denials(audit_session, care.patient.user.id)
    assert row.details["reason"] == "role_not_allowed"


@pytest.mark.parametrize(("path", "body", "change"), SECTIONS)
def test_recorder_loses_access_with_the_scope(care, db_session, path, body, change):
    entry_id = care.call(care.doctor, "POST", path, json=body).json()["id"]
    db_session.execute(
        update(ConsentRecord)
        .where(
            ConsentRecord.relationship_id == care.relationship.id,
            ConsentRecord.scope == "medical_records",
        )
        .values(revoked_at=func.now())
    )

    assert care.call(care.doctor, "PATCH", f"{path}/{entry_id}", json=change).status_code == 403
    assert care.call(care.doctor, "GET", path).status_code == 403
    assert len(care.call(care.patient, "GET", path).json()["items"]) == 1


@pytest.mark.parametrize(("path", "body", "change"), SECTIONS)
def test_entry_of_another_patient_is_not_found(
    care, create_user, make_relationship, path, body, change
):
    """The doctor recorded the entry, but the URL names a different patient."""
    entry_id = care.call(care.doctor, "POST", path, json=body).json()["id"]
    second = create_user(role="patient")
    make_relationship(second.user.id, care.doctor.user.id, ["medical_records"])

    url = f"/api/v1/patients/{second.user.id}{path}/{entry_id}"
    response = care.call(care.doctor, "PATCH", url, json=change)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "record_not_found"


@pytest.mark.parametrize("path", TABLES)
def test_entries_cannot_be_deleted(care, path):
    """BR-014: there is no delete route for these sections."""
    response = care.call(care.patient, "DELETE", f"{path}/{uuid.uuid4()}")
    assert response.status_code == 405


@pytest.mark.parametrize("path", TABLES)
def test_doctor_reads_are_audited_and_patient_reads_are_not(care, db_session, path):
    assert care.call(care.doctor, "GET", path).status_code == 200
    assert care.call(care.patient, "GET", path).status_code == 200

    [row] = audit_events(db_session, action="record.viewed", resource_id=care.patient.user.id)
    assert row.actor_id == care.doctor.user.id
    assert row.details == {"section": TABLES[path]}


def test_no_data_is_returned_when_the_read_cannot_be_audited(care, monkeypatch):
    care.call(care.doctor, "POST", "/allergies", json=ALLERGY)

    def broken(*args, **kwargs):
        raise RuntimeError("audit log unavailable")

    monkeypatch.setattr(audit, "record", broken)
    response = care.call(care.doctor, "GET", "/allergies")

    assert response.status_code == 500
    assert "Penicillin" not in response.text


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/history", {**HISTORY, "category": "rumour"}),
        ("/history", {**HISTORY, "description": "   "}),
        ("/history", {**HISTORY, "description": "x" * 1001}),
        ("/history", {**HISTORY, "description": "bad\x00text"}),
        ("/history", {**HISTORY, "onset_date": "1899-12-31"}),
        ("/history", {**HISTORY, "recorder_role": "doctor"}),  # never chosen by the caller
        ("/diagnoses", {"title": "No date"}),
        ("/allergies", {**ALLERGY, "severity": "deadly"}),
    ],
)
def test_invalid_bodies_are_rejected(care, path, body):
    response = care.call(care.doctor, "POST", path, json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize(
    "body", [{}, {"description": None}, {"category": None}, {"recorded_by_id": str(uuid.uuid4())}]
)
def test_invalid_edits_are_rejected(care, body):
    entry_id = care.call(care.patient, "POST", "/history", json=HISTORY).json()["id"]
    assert care.call(care.patient, "PATCH", f"/history/{entry_id}", json=body).status_code == 422


def test_optional_fields_can_be_cleared(care):
    entry_id = care.call(care.patient, "POST", "/history", json=HISTORY).json()["id"]
    response = care.call(care.patient, "PATCH", f"/history/{entry_id}", json={"onset_date": None})
    assert response.json()["onset_date"] is None
    assert response.json()["description"] == HISTORY["description"]


@pytest.mark.parametrize(
    ("path", "body", "field"),
    [("/history", HISTORY, "onset_date"), ("/diagnoses", DIAGNOSIS, "diagnosed_on")],
)
def test_future_dates_are_rejected(care, path, body, field):
    future = (datetime.now(UTC) + timedelta(days=3)).date().isoformat()
    response = care.call(care.doctor, "POST", path, json={**body, field: future})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "date_in_future"


def test_today_is_the_patients_day_not_the_utc_day(care, db_session, monkeypatch):
    """22:30 UTC on 1 June is already 2 June in Cairo, so 2 June is not "the future"."""

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 6, 1, 22, 30, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(common, "datetime", FrozenDatetime)
    patient_id = care.patient.user.id
    assert common.patient_today(db_session, patient_id).isoformat() == "2026-06-02"

    db_session.get(PatientProfile, patient_id).timezone = "UTC"
    db_session.flush()
    assert common.patient_today(db_session, patient_id).isoformat() == "2026-06-01"


def test_diagnoses_are_listed_latest_date_first(care):
    for title, day in (("Older", "2020-01-01"), ("Latest", "2025-01-01"), ("Middle", "2022-01-01")):
        care.call(care.doctor, "POST", "/diagnoses", json={"title": title, "diagnosed_on": day})
    titles = [d["title"] for d in care.call(care.patient, "GET", "/diagnoses").json()["items"]]
    assert titles == ["Latest", "Middle", "Older"]
