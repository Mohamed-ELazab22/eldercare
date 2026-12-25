"""GET /me/occurrences (FR-032, FR-035; SRS 6.5 rules 3 and 4; BR-010).

The clock is set to fixed moments in March 2027 (Cairo is UTC+2 then), so every status
is predictable. Answers are inserted directly here; the adherence endpoint is tested in
test_adherence.py.
"""

import uuid
from datetime import UTC, datetime

import pytest

from app.core import clock
from app.modules.medications.models import MedicationAdherenceLog
from tests.conftest import audit_events

URL = "/api/v1/me/occurrences"
SCHEDULE = {"kind": "fixed_times", "times": ["08:00", "20:00"], "start_date": "2027-03-01"}


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


def at(monkeypatch, moment: datetime) -> None:
    monkeypatch.setattr(clock, "now", lambda: moment)


def window(start: datetime, end: datetime) -> dict:
    return {"from": start.isoformat(), "to": end.isoformat()}


def answer(db_session, patient_id, medication_id, scheduled_at, response):
    db_session.add(
        MedicationAdherenceLog(
            patient_id=patient_id,
            doctor_medication_id=medication_id,
            scheduled_at=scheduled_at,
            response=response,
            responded_at=scheduled_at,
            client_operation_id=uuid.uuid4(),
            schedule_version=1,
        )
    )
    db_session.flush()


@pytest.fixture
def medication(care, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1))  # prescribed at 02:00 on 1 March, Cairo time
    response = care.prescribe(
        care.doctor,
        json={"entered_name": "Synthetic Drug A", "dosage": "5 mg", "schedule": SCHEDULE},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_status_is_derived_from_answers_and_time(care, medication, monkeypatch, db_session):
    patient_id = care.patient.user.id
    answer(db_session, patient_id, medication["id"], utc(2027, 3, 1, 6), "taken")
    answer(db_session, patient_id, medication["id"], utc(2027, 3, 2, 18), "skipped")
    at(monkeypatch, utc(2027, 3, 3, 12))

    response = care.call(care.patient, "GET", URL, params=window(utc(2027, 3, 1), utc(2027, 3, 4)))

    assert response.status_code == 200
    body = response.json()
    assert body["timezone"] == "Africa/Cairo"
    assert body["server_time"] == "2027-03-03T12:00:00Z"
    assert [(item["scheduled_at"], item["status"]) for item in body["items"]] == [
        ("2027-03-01T06:00:00Z", "taken"),
        ("2027-03-01T18:00:00Z", "not_recorded"),  # more than 24 hours, no answer
        ("2027-03-02T06:00:00Z", "not_recorded"),
        ("2027-03-02T18:00:00Z", "skipped"),
        ("2027-03-03T06:00:00Z", "due"),  # 6 hours ago: still answerable
        ("2027-03-03T18:00:00Z", "due"),  # still to come
    ]
    first = body["items"][0]
    assert first["answer_window"] == {
        "opens_at": "2027-03-01T05:00:00Z",
        "closes_at": "2027-03-02T06:00:00Z",
    }
    assert first["responded_at"] == "2027-03-01T06:00:00Z"
    assert body["items"][1]["responded_at"] is None
    assert (first["source_type"], first["verification"], first["source_state"]) == (
        "doctor_medication",
        "prescribed",
        "active",
    )
    assert (first["medication_name"], first["dosage"], first["schedule_version"]) == (
        "Synthetic Drug A",
        "5 mg",
        1,
    )


def test_exactly_24_hours_after_is_not_recorded(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 2, 6))
    items = care.call(
        care.patient, "GET", URL, params=window(utc(2027, 3, 1, 6), utc(2027, 3, 1, 7))
    ).json()["items"]
    assert [item["status"] for item in items] == ["not_recorded"]


def test_reminders_are_listed_with_their_label_and_deleted_ones_are_marked(
    care, medication, monkeypatch
):
    reminder = care.call(
        care.patient,
        "POST",
        "/api/v1/personal-reminders",
        json={"medication_name": "Vitamin", "schedule": {**SCHEDULE, "times": ["12:00"]}},
    ).json()
    at(monkeypatch, utc(2027, 3, 1, 12))  # 14:00 in Cairo, after the 12:00 reminder
    care.call(care.patient, "DELETE", f"/api/v1/personal-reminders/{reminder['id']}")

    items = care.call(
        care.patient, "GET", URL, params=window(utc(2027, 3, 1), utc(2027, 3, 3))
    ).json()["items"]

    reminder_items = [item for item in items if item["source_type"] == "personal_reminder"]
    # Created at 02:00 and deleted at 14:00 Cairo time: only the 12:00 of 1 March exists.
    assert [(item["scheduled_at"], item["source_state"]) for item in reminder_items] == [
        ("2027-03-01T10:00:00Z", "deleted")
    ]
    assert reminder_items[0]["verification"] == "patient_reported_unverified"


def test_stopped_medication_has_occurrences_only_before_the_stop(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 2, 12))
    care.call(care.doctor, "POST", f"/medications/{medication['id']}/stop", json={})

    items = care.call(
        care.patient, "GET", URL, params=window(utc(2027, 3, 1), utc(2027, 3, 5))
    ).json()["items"]
    assert [item["scheduled_at"] for item in items] == [
        "2027-03-01T06:00:00Z",
        "2027-03-01T18:00:00Z",
        "2027-03-02T06:00:00Z",
    ]
    assert {item["source_state"] for item in items} == {"stopped"}


def test_schedule_edit_changes_only_the_future(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 2, 12))
    care.call(
        care.doctor,
        "PATCH",
        f"/medications/{medication['id']}",
        json={"schedule": {**SCHEDULE, "times": ["09:00"]}},
    )
    items = care.call(
        care.patient, "GET", URL, params=window(utc(2027, 3, 2), utc(2027, 3, 4))
    ).json()["items"]
    assert [(item["scheduled_at"], item["schedule_version"]) for item in items] == [
        ("2027-03-02T06:00:00Z", 1),
        ("2027-03-03T07:00:00Z", 2),
    ]


def test_as_needed_has_no_occurrences(care, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1))
    care.call(
        care.patient,
        "POST",
        "/api/v1/personal-reminders",
        json={
            "medication_name": "Pain relief",
            "schedule": {"kind": "as_needed", "start_date": "2027-03-01"},
        },
    )
    items = care.call(
        care.patient, "GET", URL, params=window(utc(2027, 3, 1), utc(2027, 3, 8))
    ).json()["items"]
    assert items == []


def test_other_patients_data_is_never_listed(care, medication, monkeypatch, create_user):
    other = create_user(role="patient")
    at(monkeypatch, utc(2027, 3, 2))
    items = care.call(other, "GET", URL, params=window(utc(2027, 3, 1), utc(2027, 3, 3))).json()
    assert items["items"] == []


@pytest.mark.parametrize(
    "params",
    [
        {},  # both are required
        {"from": "2027-03-01T00:00:00Z"},
        window(utc(2027, 3, 2), utc(2027, 3, 1)),  # to before from
        window(utc(2027, 3, 1), utc(2027, 3, 1)),  # empty
        window(utc(2027, 3, 1), utc(2027, 4, 2)),  # more than 31 days
        {"from": "2027-03-01T00:00:00", "to": "2027-03-02T00:00:00"},  # no offset
    ],
)
def test_invalid_range_is_refused(care, params):
    assert care.call(care.patient, "GET", URL, params=params).status_code == 422


def test_reading_own_occurrences_writes_no_audit_row(care, medication, monkeypatch, db_session):
    at(monkeypatch, utc(2027, 3, 2))
    care.call(care.patient, "GET", URL, params=window(utc(2027, 3, 1), utc(2027, 3, 2)))
    assert audit_events(db_session, actor_id=care.patient.user.id, action="record.viewed") == []


def test_a_linked_catalog_product_brings_its_arabic_name(
    care, medication, synthetic_catalog, monkeypatch
):
    # Phone test: names were English only on an Arabic Home screen. A linked brand
    # product sends its Arabic name too; free text keeps only the entered name.
    brand = synthetic_catalog.product["EG-901"]  # Alphabrand / ألفابراند
    prescribed = care.prescribe(
        care.doctor,
        json={"catalog_product_id": str(brand.id), "dosage": "1 tablet", "schedule": SCHEDULE},
    )
    assert prescribed.status_code == 201, prescribed.text
    reminder = care.call(
        care.patient,
        "POST",
        "/api/v1/personal-reminders",
        json={
            "medication_name": "my alpha",
            "catalog_product_id": str(brand.id),
            "schedule": SCHEDULE,
        },
    )
    assert reminder.status_code == 201, reminder.text
    at(monkeypatch, utc(2027, 3, 1, 12))

    response = care.call(care.patient, "GET", URL, params=window(utc(2027, 3, 1), utc(2027, 3, 2)))

    assert response.status_code == 200
    names = {
        (item["medication_name"], item["medication_name_ar"]) for item in response.json()["items"]
    }
    assert names == {
        (prescribed.json()["entered_name"], "ألفابراند"),
        ("my alpha", "ألفابراند"),
        ("Synthetic Drug A", None),  # free text: no catalog link
    }
