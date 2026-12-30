"""Personal reminders (FR-029, FR-030, FR-031; BR-006) and the time-zone change
(SRS 6.5 rule 5)."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.modules.medications.models import PersonalReminder
from app.modules.scheduling.models import ScheduleVersion
from tests.conftest import audit_events, auth_header, cairo_today, denials

URL = "/api/v1/personal-reminders"


def schedule(**changes) -> dict:
    """21:00 from the patient's today, built when the test runs (see cairo_today)."""
    start = cairo_today().isoformat()
    return {"kind": "fixed_times", "times": ["21:00"], "start_date": start, **changes}


def new(**changes) -> dict:
    return {
        "medication_name": "Synthetic Vitamin",
        "dosage_note": "1 capsule",
        "schedule": schedule(),
        **changes,
    }


def versions(db_session, source_id):
    return list(
        db_session.scalars(
            select(ScheduleVersion)
            .where(ScheduleVersion.source_id == source_id)
            .order_by(ScheduleVersion.version)
        )
    )


@pytest.fixture
def reminder(care):
    response = care.call(care.patient, "POST", URL, json=new())
    assert response.status_code == 201, response.text
    return response.json()


def test_patient_creates_a_private_reminder(care, reminder, db_session):
    assert reminder["record_type"] == "personal_reminder"
    assert reminder["verification"] == "patient_reported_unverified"
    assert reminder["shared_with_doctors"] is False
    assert reminder["version"] == 1
    [version] = versions(db_session, reminder["id"])
    assert version.source_type == "personal_reminder" and version.effective_to is None
    actions = [row.action for row in audit_events(db_session, resource_id=reminder["id"])]
    assert actions == ["personal_reminder.created"]

    listed = care.call(care.patient, "GET", URL).json()["items"]
    assert [item["id"] for item in listed] == [reminder["id"]]


def test_doctors_see_only_shared_reminders(care, reminder, db_session):
    assert care.call(care.doctor, "GET", "/personal-reminders").json()["items"] == []

    response = care.call(
        care.patient, "PATCH", f"{URL}/{reminder['id']}", json={"shared_with_doctors": True}
    )
    assert response.json()["shared_with_doctors"] is True
    [shared] = care.call(care.doctor, "GET", "/personal-reminders").json()["items"]
    assert shared["id"] == reminder["id"]
    assert shared["verification"] == "patient_reported_unverified"

    care.call(care.patient, "PATCH", f"{URL}/{reminder['id']}", json={"shared_with_doctors": False})
    assert care.call(care.other_doctor, "GET", "/personal-reminders").json()["items"] == []

    actions = [row.action for row in audit_events(db_session, resource_id=reminder["id"])]
    assert actions == [
        "personal_reminder.created",
        "personal_reminder.shared",
        "personal_reminder.unshared",
    ]
    viewed = audit_events(db_session, action="record.viewed", resource_id=care.patient.user.id)
    assert {row.details["section"] for row in viewed} == {"personal_reminders"}


def test_shared_at_creation(care, db_session):
    created = care.call(care.patient, "POST", URL, json=new(shared_with_doctors=True))
    actions = [row.action for row in audit_events(db_session, resource_id=created.json()["id"])]
    assert actions == ["personal_reminder.created", "personal_reminder.shared"]


def test_edit_name_and_schedule(care, reminder, db_session):
    changed = schedule(times=["08:00", "21:00"])
    response = care.call(
        care.patient,
        "PATCH",
        f"{URL}/{reminder['id']}",
        json={"medication_name": "Renamed", "schedule": changed},
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["medication_name"], body["version"]) == ("Renamed", 2)
    old, new = versions(db_session, reminder["id"])
    assert old.effective_to == new.effective_from
    actions = [row.action for row in audit_events(db_session, resource_id=reminder["id"])]
    assert actions == ["personal_reminder.created", "personal_reminder.updated"]


def test_unchanged_values_write_no_audit_row(care, reminder, db_session):
    care.call(
        care.patient,
        "PATCH",
        f"{URL}/{reminder['id']}",
        json={"medication_name": new()["medication_name"], "schedule": schedule()},
    )
    actions = [row.action for row in audit_events(db_session, resource_id=reminder["id"])]
    assert actions == ["personal_reminder.created"]


def test_delete_is_soft_and_hides_the_reminder(care, reminder, db_session):
    care.call(care.patient, "PATCH", f"{URL}/{reminder['id']}", json={"shared_with_doctors": True})

    response = care.call(care.patient, "DELETE", f"{URL}/{reminder['id']}")

    assert response.status_code == 204
    row = db_session.get(PersonalReminder, reminder["id"])
    assert row.is_deleted and row.deleted_at is not None  # kept for its history
    [version] = versions(db_session, reminder["id"])
    assert version.effective_to is not None
    assert care.call(care.patient, "GET", URL).json()["items"] == []
    assert care.call(care.doctor, "GET", "/personal-reminders").json()["items"] == []
    for method, body in (("PATCH", {"dosage_note": "x"}), ("DELETE", None)):
        again = care.call(care.patient, method, f"{URL}/{reminder['id']}", json=body)
        assert again.status_code == 404


def test_another_patients_reminder_is_not_found(care, reminder, create_user):
    other = create_user(role="patient")
    for method, body in (("PATCH", {"dosage_note": "x"}), ("DELETE", None)):
        response = care.call(other, method, f"{URL}/{reminder['id']}", json=body)
        assert response.status_code == 404
    assert care.call(other, "GET", URL).json()["items"] == []


def test_doctors_cannot_use_the_patient_endpoints(care, reminder, audit_session):
    for method, url, body in (
        ("GET", URL, None),
        ("POST", URL, new()),
        ("PATCH", f"{URL}/{reminder['id']}", {"dosage_note": "x"}),
        ("DELETE", f"{URL}/{reminder['id']}", None),
    ):
        assert care.call(care.doctor, method, url, json=body).status_code == 403
    assert len(denials(audit_session, care.doctor.user.id)) == 4


def test_patient_uses_own_list_not_the_doctor_view(care, audit_session):
    response = care.call(care.patient, "GET", "/personal-reminders")
    assert response.status_code == 403  # the doctor view is for doctors only


def _ended_two_days_ago() -> dict:
    today = cairo_today()
    return new(
        schedule=schedule(
            start_date=(today - timedelta(days=5)).isoformat(),
            end_date=(today - timedelta(days=2)).isoformat(),
        )
    )


# Each case builds its body when the test runs, so the dates are never yesterday's.
@pytest.mark.parametrize(
    "make_body",
    [
        lambda: new(medication_name=" "),
        lambda: new(dosage_note="x" * 201),
        lambda: new(schedule=schedule(kind="as_needed")),
        _ended_two_days_ago,
        lambda: new(prescribed_by="x"),
    ],
    ids=["blank-name", "long-note", "as-needed-with-times", "ended", "prescribed-by"],
)
def test_invalid_reminder_is_refused(care, make_body):
    assert care.call(care.patient, "POST", URL, json=make_body()).status_code == 422


@pytest.mark.parametrize(
    "body", [{}, {"medication_name": None}, {"shared_with_doctors": None}, {"schedule": None}]
)
def test_invalid_edit_is_refused(care, reminder, body):
    response = care.call(care.patient, "PATCH", f"{URL}/{reminder['id']}", json=body)
    assert response.status_code == 422


def test_as_needed_reminder(care):
    body = new(schedule={"kind": "as_needed", "start_date": cairo_today().isoformat()})
    assert care.call(care.patient, "POST", URL, json=body).status_code == 201


# --- time-zone change ---------------------------------------------------------------


def test_time_zone_change_continues_running_schedules_in_the_new_zone(care, reminder, db_session):
    medication = care.prescribe(
        care.doctor,
        json={"entered_name": "Synthetic Drug", "dosage": "1", "schedule": schedule()},
    ).json()
    stopped = care.prescribe(
        care.doctor,
        json={"entered_name": "Old Drug", "dosage": "1", "schedule": schedule()},
    ).json()
    care.call(care.doctor, "POST", f"/medications/{stopped['id']}/stop", json={})

    response = care.call(
        care.patient,
        "PATCH",
        "/api/v1/profiles/me/patient",
        json={"timezone": "Europe/Berlin"},
    )
    assert response.status_code == 200

    for source_id in (reminder["id"], medication["id"]):
        old, new = versions(db_session, source_id)
        assert (old.timezone, new.timezone) == ("Africa/Cairo", "Europe/Berlin")
        assert old.effective_to == new.effective_from and new.effective_to is None
        assert new.schedule == old.schedule
    assert care.call(care.patient, "GET", URL).json()["items"][0]["version"] == 2
    assert len(versions(db_session, stopped["id"])) == 1  # a stopped one stays stopped


def test_same_time_zone_or_other_fields_change_nothing(care, reminder, db_session, client):
    for body in ({"timezone": "Africa/Cairo"}, {"gender": "female"}):
        response = client.patch(
            "/api/v1/profiles/me/patient", json=body, headers=auth_header(care.patient.access_token)
        )
        assert response.status_code == 200
    assert len(versions(db_session, reminder["id"])) == 1
