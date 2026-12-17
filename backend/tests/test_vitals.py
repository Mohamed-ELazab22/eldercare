"""Vital signs (FR-022, FR-023, SRS 6.7, BR-013–BR-015)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.modules.records.models import VitalSign
from tests.conftest import audit_events, denials

BP = {"systolic": 130, "diastolic": 85}


def _at(**ago) -> str:
    return (datetime.now(UTC) - timedelta(**ago)).isoformat()


def _body(vital_type="blood_pressure", value=None, measured_at=None) -> dict:
    return {
        "vital_type": vital_type,
        "value": value if value is not None else BP,
        "measured_at": measured_at or _at(hours=1),
    }


@pytest.fixture
def add(care):
    def _add(who=None, **kwargs) -> dict:
        response = care.call(who or care.patient, "POST", "/vitals", json=_body(**kwargs))
        assert response.status_code == 201, response.text
        return response.json()

    return _add


@pytest.mark.parametrize(
    ("vital_type", "value"),
    [
        # Every limit is inclusive (SRS 6.7).
        ("blood_pressure", {"systolic": 60, "diastolic": 30}),
        ("blood_pressure", {"systolic": 260, "diastolic": 160}),
        ("heart_rate", {"value": 20}),
        ("heart_rate", {"value": 250}),
        ("temperature", {"value": 30}),
        ("temperature", {"value": 36.6}),
        ("temperature", {"value": 43}),
        ("oxygen_saturation", {"value": 50}),
        ("oxygen_saturation", {"value": 100}),
        ("weight", {"value": 20}),
        ("weight", {"value": 72.5}),
        ("weight", {"value": 300}),
    ],
)
def test_accepted_values_are_stored_exactly(care, add, vital_type, value):
    created = add(vital_type=vital_type, value=value)
    assert created["value"] == value
    assert created["recorder"]["role"] == "patient"
    [listed] = care.call(care.patient, "GET", "/vitals").json()["items"]
    assert listed == created


@pytest.mark.parametrize(
    ("vital_type", "value", "code"),
    [
        ("blood_pressure", {"systolic": 59, "diastolic": 40}, "vital_out_of_range"),
        ("blood_pressure", {"systolic": 261, "diastolic": 85}, "vital_out_of_range"),
        ("blood_pressure", {"systolic": 130, "diastolic": 29}, "vital_out_of_range"),
        ("blood_pressure", {"systolic": 200, "diastolic": 161}, "vital_out_of_range"),
        ("blood_pressure", {"systolic": 85, "diastolic": 85}, "vital_value_invalid"),
        ("blood_pressure", {"systolic": 85, "diastolic": 130}, "vital_value_invalid"),
        ("blood_pressure", {"value": 130}, "vital_value_invalid"),
        ("heart_rate", {"value": 19}, "vital_out_of_range"),
        ("heart_rate", {"value": 251}, "vital_out_of_range"),
        ("heart_rate", {"value": 72.5}, "vital_value_invalid"),
        ("heart_rate", BP, "vital_value_invalid"),
        ("temperature", {"value": 29.9}, "vital_out_of_range"),
        ("temperature", {"value": 43.1}, "vital_out_of_range"),
        ("temperature", {"value": 36.65}, "validation_error"),  # one decimal place at most
        ("oxygen_saturation", {"value": 49}, "vital_out_of_range"),
        ("oxygen_saturation", {"value": 101}, "vital_out_of_range"),
        ("weight", {"value": 19.9}, "vital_out_of_range"),
        ("weight", {"value": 300.1}, "vital_out_of_range"),
        ("weight", {"value": "NaN"}, "validation_error"),
        ("mood", {"value": 5}, "validation_error"),
    ],
)
def test_implausible_values_are_rejected(care, db_session, vital_type, value, code):
    response = care.call(care.patient, "POST", "/vitals", json=_body(vital_type, value))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    query = select(VitalSign).where(VitalSign.patient_id == care.patient.user.id)
    assert db_session.scalars(query).all() == []


def test_out_of_range_error_names_the_limits_but_not_the_value(care):
    response = care.call(care.patient, "POST", "/vitals", json=_body("heart_rate", {"value": 987}))
    assert response.json()["error"]["details"] == {"field": "value", "min": 20, "max": 250}
    assert "987" not in response.text


@pytest.mark.parametrize(
    ("offset", "expected"),
    [
        (timedelta(days=-400), 201),
        (timedelta(minutes=4, seconds=30), 201),  # phone clock slightly ahead
        (timedelta(minutes=5, seconds=30), 422),
        (timedelta(days=1), 422),
    ],
)
def test_measurement_time_limits(care, offset, expected):
    measured_at = (datetime.now(UTC) + offset).isoformat()
    response = care.call(care.patient, "POST", "/vitals", json=_body(measured_at=measured_at))
    assert response.status_code == expected
    if expected == 422:
        assert response.json()["error"]["code"] == "measured_in_future"


@pytest.mark.parametrize("measured_at", ["2026-01-01T10:00:00", "0001-01-01T00:00:00+14:00"])
def test_time_needs_an_offset_and_a_sensible_year(care, measured_at):
    response = care.call(care.patient, "POST", "/vitals", json=_body(measured_at=measured_at))
    assert response.status_code == 422


def test_list_filters_by_type_and_period_newest_first(care, add):
    add(measured_at=_at(days=60), value={"systolic": 120, "diastolic": 80})
    add(measured_at=_at(days=20), value={"systolic": 125, "diastolic": 80})
    add(measured_at=_at(days=2), value={"systolic": 135, "diastolic": 80})
    add(vital_type="heart_rate", value={"value": 70}, measured_at=_at(days=1))

    def systolic(days):
        params = {"vital_type": "blood_pressure", "days": days}
        items = care.call(care.patient, "GET", "/vitals", params=params).json()["items"]
        return [item["value"]["systolic"] for item in items]

    assert systolic(7) == [135]
    assert systolic(30) == [135, 125]
    assert systolic(90) == [135, 125, 120]
    everything = care.call(care.patient, "GET", "/vitals").json()
    assert everything["total"] == 4
    assert everything["items"][0]["vital_type"] == "heart_rate"


def test_list_pages(care, add):
    for hours in (1, 2, 3):
        add(measured_at=_at(hours=hours))
    page = care.call(care.patient, "GET", "/vitals", params={"limit": 2, "offset": 2}).json()
    assert page["total"] == 3
    assert len(page["items"]) == 1


@pytest.mark.parametrize("params", [{"days": 0}, {"days": 91}, {"limit": 501}, {"vital_type": "x"}])
def test_invalid_filters_are_rejected(care, params):
    assert care.call(care.patient, "GET", "/vitals", params=params).status_code == 422


def test_unlinked_patient_records_vitals(client, create_user):
    """FR-022: no linked doctor is needed."""
    patient = create_user(role="patient")
    response = client.post(
        f"/api/v1/patients/{patient.user.id}/vitals",
        json=_body(),
        headers={"Authorization": f"Bearer {patient.access_token}"},
    )
    assert response.status_code == 201


def test_recorder_corrects_value_and_time(care, add, db_session):
    entry = add(who=care.doctor)
    new_time = _at(hours=5)
    response = care.call(
        care.doctor,
        "PATCH",
        f"/vitals/{entry['id']}",
        json={"value": {"systolic": 140, "diastolic": 90}, "measured_at": new_time},
    )
    assert response.status_code == 200
    assert response.json()["value"] == {"systolic": 140, "diastolic": 90}
    assert datetime.fromisoformat(response.json()["measured_at"]) == datetime.fromisoformat(
        new_time
    )
    events = audit_events(db_session, resource_id=uuid.UUID(entry["id"]))
    assert {event.action for event in events} == {"record.created", "record.updated"}
    assert all(e.details == {"patient_id": str(care.patient.user.id)} for e in events)


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"value": None},
        {"value": {"value": 130}},  # wrong shape for blood pressure
        {"value": {"systolic": 300, "diastolic": 90}},
        {"measured_at": "2999-01-01T00:00:00Z"},
        {"vital_type": "weight", "value": {"value": 70}},  # the type never changes
    ],
)
def test_invalid_corrections_are_rejected(care, add, change):
    entry = add()
    assert (
        care.call(care.patient, "PATCH", f"/vitals/{entry['id']}", json=change).status_code == 422
    )
    assert care.call(care.patient, "GET", "/vitals").json()["items"] == [entry]


def test_nobody_edits_someone_elses_vital(care, add, audit_session):
    by_patient, by_doctor = add(), add(who=care.doctor)
    change = {"value": {"systolic": 100, "diastolic": 70}}
    for who, entry in (
        (care.doctor, by_patient),
        (care.other_doctor, by_doctor),
        (care.patient, by_doctor),
    ):
        response = care.call(who, "PATCH", f"/vitals/{entry['id']}", json=change)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "not_recorder"
        assert len(denials(audit_session, who.user.id)) == 1


def test_patient_deletes_own_vital_for_good(care, add, db_session):
    entry = add()
    entry_id = uuid.UUID(entry["id"])

    assert care.call(care.patient, "DELETE", f"/vitals/{entry_id}").status_code == 204

    query = select(VitalSign).where(VitalSign.id == entry_id)
    assert db_session.scalars(query).all() == []
    assert care.call(care.patient, "DELETE", f"/vitals/{entry_id}").status_code == 404
    [row] = audit_events(db_session, resource_id=entry_id, action="record.deleted")
    assert row.actor_id == care.patient.user.id
    assert row.resource_type == "vital_signs"
    assert row.details == {"patient_id": str(care.patient.user.id)}


def test_patient_cannot_delete_a_doctors_vital(care, add):
    entry = add(who=care.doctor)
    response = care.call(care.patient, "DELETE", f"/vitals/{entry['id']}")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "not_recorder"


def test_doctor_cannot_delete_vitals_not_even_own(care, add, audit_session):
    """BR-014: doctors do not delete vital signs."""
    entry = add(who=care.doctor)
    response = care.call(care.doctor, "DELETE", f"/vitals/{entry['id']}")
    assert response.status_code == 403
    [row] = denials(audit_session, care.doctor.user.id)
    assert row.details["reason"] == "role_not_allowed"
    assert care.call(care.patient, "GET", "/vitals").json()["total"] == 1


def test_doctor_read_is_audited_with_the_section_only(care, add, db_session):
    add()
    assert care.call(care.doctor, "GET", "/vitals").status_code == 200
    [row] = audit_events(db_session, action="record.viewed", resource_id=care.patient.user.id)
    assert row.actor_id == care.doctor.user.id
    assert row.details == {"section": "vital_signs"}
