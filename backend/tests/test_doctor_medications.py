"""Doctor-managed medications (FR-027, FR-028; BR-005, BR-016; SRS 6.5 rule 5)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.modules.scheduling.models import ScheduleVersion
from tests.conftest import audit_events, cairo_today, denials


def schedule(**changes) -> dict:
    """Twice a day from the patient's today, built when the test runs (see cairo_today)."""
    start = cairo_today().isoformat()
    return {"kind": "fixed_times", "times": ["08:00", "20:00"], "start_date": start, **changes}


def new(**changes) -> dict:
    return {
        "entered_name": "Synthetic Drug A",
        "dosage": "1 tablet 5 mg",
        "schedule": schedule(),
        **changes,
    }


# A well-formed check id, for requests that must fail before the check is looked at.
ANY_CHECK = "00000000-0000-4000-8000-000000000000"


def versions(db_session, medication_id):
    return list(
        db_session.scalars(
            select(ScheduleVersion)
            .where(ScheduleVersion.source_id == medication_id)
            .order_by(ScheduleVersion.version)
        )
    )


@pytest.fixture
def medication(care):
    response = care.prescribe(care.doctor, json=new())
    assert response.status_code == 201, response.text
    return response.json()


def test_doctor_prescribes(care, medication, db_session):
    assert medication["record_type"] == "doctor_medication"
    assert medication["mapping_status"] == "unmapped"
    assert medication["status"] == medication["state"] == "active"
    assert medication["version"] == 1
    assert medication["prescriber"] == {
        "user_id": str(care.doctor.user.id),
        "full_name": "Dr. One",
    }
    assert medication["schedule"]["days_of_week"] == [1, 2, 3, 4, 5, 6, 7]
    [version] = versions(db_session, medication["id"])
    assert version.version == 1 and version.effective_to is None
    assert version.timezone == "Africa/Cairo"
    [event] = audit_events(db_session, resource_id=medication["id"])
    assert event.action == "medication.created"
    assert event.details == {"patient_id": str(care.patient.user.id)}  # no name or dose


def test_patient_and_every_linked_doctor_see_it(care, medication, db_session):
    for who in (care.patient, care.doctor, care.other_doctor):
        response = care.call(who, "GET", "/medications")
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [medication["id"]]

    viewed = audit_events(db_session, action="record.viewed", resource_id=care.patient.user.id)
    # Prescribing ran a safety check, which reads the allergies (ADR-034): not a list read.
    viewed = [row for row in viewed if row.details.get("via") != "safety_check"]
    assert {(row.actor_id, row.details["section"]) for row in viewed} == {
        (care.doctor.user.id, "medications"),
        (care.other_doctor.user.id, "medications"),
    }  # the patient's own reading is not logged


def test_patient_cannot_prescribe_edit_or_stop(care, medication, audit_session):
    path = f"/medications/{medication['id']}"
    for method, url, body in (
        ("POST", "/medications", new()),
        ("PATCH", path, {"dosage": "2 tablets"}),
        ("POST", f"{path}/stop", {}),
    ):
        response = care.call(care.patient, method, url, json=body)
        assert response.status_code == 403
    assert len(denials(audit_session, care.patient.user.id)) == 3


def test_only_the_prescriber_edits_or_stops(care, medication, audit_session):
    path = f"/medications/{medication['id']}"
    edit = care.call(care.other_doctor, "PATCH", path, json={"dosage": "2 tablets"})
    stop = care.call(care.other_doctor, "POST", f"{path}/stop", json={})

    for response in (edit, stop):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "not_prescriber"
    rows = denials(audit_session, care.other_doctor.user.id)
    assert [row.details["reason"] for row in rows] == ["not_prescriber", "not_prescriber"]


def test_dosage_edit_keeps_the_schedule_version(care, medication, db_session):
    response = care.call(
        care.doctor,
        "PATCH",
        f"/medications/{medication['id']}",
        json={"dosage": "2 tablets", "instructions": "With water"},
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["dosage"], body["instructions"], body["version"]) == (
        "2 tablets",
        "With water",
        1,
    )
    assert len(versions(db_session, medication["id"])) == 1
    actions = [row.action for row in audit_events(db_session, resource_id=medication["id"])]
    assert actions == ["medication.created", "medication.updated"]


def test_schedule_edit_starts_a_new_version(care, medication, db_session):
    changed = schedule(times=["09:00"])
    response = care.call(
        care.doctor, "PATCH", f"/medications/{medication['id']}", json={"schedule": changed}
    )

    assert response.status_code == 200
    assert response.json()["version"] == 2
    assert response.json()["schedule"]["times"] == ["09:00"]
    old, new = versions(db_session, medication["id"])
    assert old.effective_to == new.effective_from
    assert new.effective_to is None and new.schedule["times"] == ["09:00"]


def test_sending_the_same_schedule_is_not_a_new_version(care, medication, db_session):
    response = care.call(
        care.doctor, "PATCH", f"/medications/{medication['id']}", json={"schedule": schedule()}
    )
    assert response.json()["version"] == 1
    assert len(versions(db_session, medication["id"])) == 1


def test_stop_ends_the_schedule_and_freezes_the_medication(care, medication, db_session):
    path = f"/medications/{medication['id']}"
    response = care.call(care.doctor, "POST", f"{path}/stop", json={"reason": "Course finished"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == body["state"] == "stopped"
    assert body["stopped_reason"] == "Course finished"
    assert body["stopped_at"] is not None
    [version] = versions(db_session, medication["id"])
    assert version.effective_to is not None

    for method, url, payload in (("PATCH", path, {"dosage": "x"}), ("POST", f"{path}/stop", {})):
        again = care.call(care.doctor, method, url, json=payload)
        assert again.status_code == 409
        assert again.json()["error"]["code"] == "medication_stopped"
    # Stopped medications stay visible, after the active ones.
    care.prescribe(care.doctor, json=new())
    listed = care.call(care.other_doctor, "GET", "/medications").json()["items"]
    assert [item["status"] for item in listed] == ["active", "stopped"]


def test_completed_is_derived_from_the_end_date(care, monkeypatch):
    ending = schedule(end_date=cairo_today().isoformat())
    created = care.prescribe(care.doctor, json=new(schedule=ending))
    assert created.json()["state"] == "active"

    monkeypatch.setattr(clock, "now", lambda: datetime.now(UTC) + timedelta(days=3))
    [item] = care.call(care.patient, "GET", "/medications").json()["items"]
    assert (item["status"], item["state"]) == ("active", "completed")


def test_end_date_in_the_past_is_refused(care, medication):
    yesterday = (cairo_today() - timedelta(days=2)).isoformat()
    past = schedule(start_date=yesterday, end_date=yesterday)
    for method, url, body in (
        ("POST", "/medications", new(schedule=past, safety_check_id=ANY_CHECK)),
        ("PATCH", f"/medications/{medication['id']}", {"schedule": past}),
    ):
        response = care.call(care.doctor, method, url, json=body)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "end_date_in_past"


# Each case builds its body when the test runs, so the start date is never yesterday's.
@pytest.mark.parametrize(
    "make_body",
    [
        lambda: new(entered_name=""),
        lambda: new(dosage="x" * 201),
        lambda: new(schedule=schedule(times=[])),
        lambda: new(schedule=schedule(days_of_week=[9])),
        lambda: new(mapping_status="mapped"),  # not something the client sets
        lambda: new(active_ingredients=["x"]),  # ingredients come from the catalog (M5)
    ],
    ids=["no-name", "long-dosage", "no-times", "bad-weekday", "mapping-status", "ingredients"],
)
def test_invalid_medication_is_refused(care, make_body):
    body = {**make_body(), "safety_check_id": ANY_CHECK}
    assert care.call(care.doctor, "POST", "/medications", json=body).status_code == 422


@pytest.mark.parametrize(
    "body", [{}, {"entered_name": "Other"}, {"dosage": None}, {"schedule": None}]
)
def test_invalid_edit_is_refused(care, medication, body):
    response = care.call(care.doctor, "PATCH", f"/medications/{medication['id']}", json=body)
    assert response.status_code == 422


def test_unknown_or_other_patients_medication_is_not_found(
    care, medication, create_user, make_relationship
):
    other = create_user(role="patient")
    make_relationship(other.user.id, care.doctor.user.id, ["medications"])
    url = f"/api/v1/patients/{other.user.id}/medications/{medication['id']}"

    response = care.call(care.doctor, "PATCH", url, json={"dosage": "x"})
    assert response.status_code == 404
    missing = f"/medications/{'0' * 8}-0000-4000-8000-{'0' * 12}"
    assert care.call(care.doctor, "PATCH", missing, json={"dosage": "x"}).status_code == 404


def test_doctor_without_the_medications_scope_is_refused(
    client, create_user, create_doctor, make_relationship, audit_session
):
    from tests.conftest import auth_header

    patient = create_user(role="patient")
    doctor = create_doctor()
    make_relationship(patient.user.id, doctor.user.id, ["medical_records"])
    url = f"/api/v1/patients/{patient.user.id}/medications"

    response = client.get(url, headers=auth_header(doctor.access_token))
    assert response.status_code == 403
    [row] = denials(audit_session, doctor.user.id)
    assert (row.details["reason"], row.details["scope"]) == ("scope_not_granted", "medications")


@pytest.mark.parametrize("path", ["/medications", "/personal-reminders", "/adherence"])
def test_no_data_when_the_read_cannot_be_audited(care, medication, monkeypatch, path):
    """BR-015 for medications: the audit row is saved before the data is returned."""
    from app.modules.medications import common

    def broken_record(*args, **kwargs):
        raise RuntimeError("audit storage unavailable")

    monkeypatch.setattr(common.audit, "record", broken_record)
    response = care.call(care.doctor, "GET", path)

    assert response.status_code == 500
    assert "items" not in response.text and "Synthetic" not in response.text
