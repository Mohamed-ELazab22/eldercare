"""Answers and adherence summaries (FR-034, FR-036, FR-037; BR-010, BR-017; SRS 6.5
rule 4). The clock is set to fixed moments in March 2027 (Cairo is UTC+2)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.modules.medications import adherence
from app.modules.medications.models import MedicationAdherenceLog
from tests.conftest import audit_events

ANSWER_URL = "/api/v1/adherence/medications"
SCHEDULE = {"kind": "fixed_times", "times": ["08:00", "20:00"], "start_date": "2027-03-01"}
FIRST_DOSE = datetime(2027, 3, 1, 6, tzinfo=UTC)  # 08:00 in Cairo


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


def at(monkeypatch, moment: datetime) -> None:
    monkeypatch.setattr(clock, "now", lambda: moment)


def body(source, scheduled_at=FIRST_DOSE, response="taken", operation_id=None, kind=None):
    return {
        "source_type": kind or source["record_type"],
        "source_id": source["id"],
        "scheduled_at": scheduled_at.isoformat(),
        "response": response,
        "client_operation_id": str(operation_id or uuid.uuid4()),
    }


def log_count(db_session) -> int:
    return db_session.scalar(select(func.count()).select_from(MedicationAdherenceLog))


@pytest.fixture
def medication(care, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1))
    response = care.prescribe(
        care.doctor,
        json={"entered_name": "Synthetic Drug A", "dosage": "5 mg", "schedule": SCHEDULE},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def reminder(care, medication):
    response = care.call(
        care.patient,
        "POST",
        "/api/v1/personal-reminders",
        json={"medication_name": "Vitamin", "schedule": {**SCHEDULE, "times": ["12:00"]}},
    )
    return response.json()


# --- recording an answer ------------------------------------------------------------


def test_answer_is_saved_once_and_a_retry_returns_it(care, medication, monkeypatch, db_session):
    at(monkeypatch, utc(2027, 3, 1, 6, 5))
    before = log_count(db_session)
    payload = body(medication)

    first = care.call(care.patient, "POST", ANSWER_URL, json=payload)
    retry = care.call(care.patient, "POST", ANSWER_URL, json=payload)

    assert (first.status_code, retry.status_code) == (201, 200)
    assert first.json() == retry.json()
    saved = first.json()
    assert saved["response"] == "taken"
    assert saved["scheduled_at"] == "2027-03-01T06:00:00Z"
    assert saved["responded_at"] == "2027-03-01T06:05:00Z"
    assert saved["schedule_version"] == 1
    assert log_count(db_session) == before + 1  # no duplicate (FR-037)
    # Single answers are not audited: the adherence log is their record.
    assert (
        audit_events(db_session, actor_id=care.patient.user.id, action="adherence.recorded") == []
    )


def test_a_different_second_answer_is_refused_with_the_saved_one(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1, 7))
    saved = care.call(care.patient, "POST", ANSWER_URL, json=body(medication)).json()

    second = care.call(care.patient, "POST", ANSWER_URL, json=body(medication, response="skipped"))

    assert second.status_code == 409
    error = second.json()["error"]
    assert error["code"] == "already_answered"
    assert error["details"]["existing"] == saved


def test_the_same_answer_with_a_new_operation_id_is_also_refused(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1, 7))
    care.call(care.patient, "POST", ANSWER_URL, json=body(medication))
    again = care.call(care.patient, "POST", ANSWER_URL, json=body(medication))
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_answered"


def test_reusing_an_operation_id_for_another_answer_is_refused(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1, 19))
    operation_id = uuid.uuid4()
    care.call(care.patient, "POST", ANSWER_URL, json=body(medication, operation_id=operation_id))

    for changed in (
        body(medication, response="skipped", operation_id=operation_id),
        body(medication, scheduled_at=utc(2027, 3, 1, 18), operation_id=operation_id),
    ):
        response = care.call(care.patient, "POST", ANSWER_URL, json=changed)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "operation_id_reused"


def test_another_patient_cannot_replay_an_operation_id(care, medication, monkeypatch, create_user):
    at(monkeypatch, utc(2027, 3, 1, 7))
    operation_id = uuid.uuid4()
    care.call(care.patient, "POST", ANSWER_URL, json=body(medication, operation_id=operation_id))
    other = create_user(role="patient")

    response = care.call(
        other, "POST", ANSWER_URL, json=body(medication, operation_id=operation_id)
    )
    assert response.status_code == 409
    assert "existing" not in response.json()["error"]["details"]  # nothing of it is shown


def test_a_lost_race_is_answered_like_any_second_answer(care, medication, monkeypatch, db_session):
    """Two different answers arrive at the same moment: both pass the "already answered?"
    check, and the database's unique constraint stops the second insert."""
    at(monkeypatch, utc(2027, 3, 1, 7))
    winner = care.call(care.patient, "POST", ANSWER_URL, json=body(medication)).json()
    real_lookup = adherence.existing_answer
    calls = []

    def lookup_that_misses_once(*args):
        calls.append(args)
        return None if len(calls) == 1 else real_lookup(*args)

    monkeypatch.setattr(adherence, "existing_answer", lookup_that_misses_once)
    loser = care.call(care.patient, "POST", ANSWER_URL, json=body(medication, response="skipped"))

    assert loser.status_code == 409
    assert loser.json()["error"]["details"]["existing"] == winner
    assert len(calls) == 2


def test_a_lost_race_with_the_same_request_is_a_replay(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1, 7))
    payload = body(medication)
    saved = care.call(care.patient, "POST", ANSWER_URL, json=payload).json()
    real_lookup = adherence._by_operation_id
    calls = []

    def lookup_that_misses_once(*args):
        calls.append(args)
        return None if len(calls) == 1 else real_lookup(*args)

    monkeypatch.setattr(adherence, "_by_operation_id", lookup_that_misses_once)
    monkeypatch.setattr(adherence, "existing_answer", lambda *args: None)
    again = care.call(care.patient, "POST", ANSWER_URL, json=payload)

    assert again.status_code == 200
    assert again.json() == saved


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (FIRST_DOSE - timedelta(hours=1, seconds=1), 422),
        (FIRST_DOSE - timedelta(hours=1), 201),  # the window opens 1 hour before
        (FIRST_DOSE + timedelta(hours=24), 201),  # and closes 24 hours after
        (FIRST_DOSE + timedelta(hours=24, seconds=1), 422),
    ],
)
def test_answer_window(care, medication, monkeypatch, now, expected):
    at(monkeypatch, now)
    response = care.call(care.patient, "POST", ANSWER_URL, json=body(medication))
    assert response.status_code == expected
    if expected == 422:
        error = response.json()["error"]
        assert error["code"] == "outside_answer_window"
        assert error["details"]["opens_at"] == "2027-03-01T05:00:00+00:00"


def test_a_time_that_is_not_in_the_schedule_is_refused(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1, 7))
    response = care.call(
        care.patient, "POST", ANSWER_URL, json=body(medication, scheduled_at=utc(2027, 3, 1, 6, 30))
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "not_an_occurrence"


def test_offset_in_the_request_does_not_matter(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1, 7))
    payload = body(medication)
    payload["scheduled_at"] = "2027-03-01T08:00:00+02:00"  # the same instant, Cairo offset
    response = care.call(care.patient, "POST", ANSWER_URL, json=payload)
    assert response.status_code == 201
    assert response.json()["scheduled_at"] == "2027-03-01T06:00:00Z"


def test_reminder_answer(care, reminder, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1, 10, 30))
    response = care.call(
        care.patient,
        "POST",
        ANSWER_URL,
        json=body(reminder, scheduled_at=utc(2027, 3, 1, 10), response="skipped"),
    )
    assert response.status_code == 201
    assert response.json()["source_type"] == "personal_reminder"


def test_unknown_foreign_or_deleted_sources_are_not_found(
    care, medication, reminder, monkeypatch, create_user, make_relationship
):
    at(monkeypatch, utc(2027, 3, 1, 10, 30))
    other = create_user(role="patient")
    cases = [
        (other, body(medication)),  # someone else's medication
        (care.patient, {**body(medication), "source_id": str(uuid.uuid4())}),
        (care.patient, body(medication, kind="personal_reminder")),  # wrong type for the id
    ]
    for who, payload in cases:
        response = care.call(who, "POST", ANSWER_URL, json=payload)
        assert response.status_code == 404, payload
        assert response.json()["error"]["code"] == "source_not_found"

    care.call(care.patient, "DELETE", f"/api/v1/personal-reminders/{reminder['id']}")
    deleted = care.call(
        care.patient, "POST", ANSWER_URL, json=body(reminder, scheduled_at=utc(2027, 3, 1, 10))
    )
    assert deleted.status_code == 404


def test_stopped_medication_can_be_answered_only_before_the_stop(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1, 12))
    care.call(care.doctor, "POST", f"/medications/{medication['id']}/stop", json={})

    before = care.call(care.patient, "POST", ANSWER_URL, json=body(medication))
    after = care.call(
        care.patient, "POST", ANSWER_URL, json=body(medication, scheduled_at=utc(2027, 3, 1, 18))
    )
    assert before.status_code == 201
    assert after.status_code == 422  # no occurrence exists after the stop


def test_answer_after_an_edit_keeps_its_version(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 1, 7))
    care.call(care.patient, "POST", ANSWER_URL, json=body(medication))
    care.call(
        care.doctor,
        "PATCH",
        f"/medications/{medication['id']}",
        json={"schedule": {**SCHEDULE, "times": ["09:00"]}},
    )
    at(monkeypatch, utc(2027, 3, 2, 7, 10))
    new = care.call(
        care.patient, "POST", ANSWER_URL, json=body(medication, scheduled_at=utc(2027, 3, 2, 7))
    )
    assert new.json()["schedule_version"] == 2
    old_time = care.call(
        care.patient, "POST", ANSWER_URL, json=body(medication, scheduled_at=utc(2027, 3, 2, 6))
    )
    assert old_time.status_code == 422  # 08:00 is no longer in the schedule


@pytest.mark.parametrize(
    "change",
    [
        {"response": "missed"},  # there is no such answer (BR-010)
        {"response": "not_recorded"},
        {"scheduled_at": "2027-03-01T06:00:00"},  # no offset
        {"client_operation_id": "abc"},
        {"source_type": "exercise"},
        {"note": "x"},
    ],
)
def test_invalid_answer_is_refused(care, medication, monkeypatch, change):
    at(monkeypatch, utc(2027, 3, 1, 7))
    response = care.call(care.patient, "POST", ANSWER_URL, json={**body(medication), **change})
    assert response.status_code == 422


# --- the summary --------------------------------------------------------------------


def answer_at(care, monkeypatch, source, scheduled_at, response):
    at(monkeypatch, scheduled_at + timedelta(minutes=5))
    saved = care.call(care.patient, "POST", ANSWER_URL, json=body(source, scheduled_at, response))
    assert saved.status_code == 201, saved.text


def test_summary_keeps_taken_skipped_and_not_recorded_separate(
    care, medication, reminder, monkeypatch, db_session
):
    answer_at(care, monkeypatch, medication, utc(2027, 3, 1, 6), "taken")
    answer_at(care, monkeypatch, medication, utc(2027, 3, 2, 6), "skipped")
    answer_at(care, monkeypatch, reminder, utc(2027, 3, 1, 10), "taken")
    at(monkeypatch, utc(2027, 3, 3, 9))  # 11:00 in Cairo on 3 March

    response = care.call(care.patient, "GET", "/adherence", params={"days": 7})

    assert response.status_code == 200
    summary = response.json()
    assert summary["days"] == 7
    assert summary["timezone"] == "Africa/Cairo"
    # 7 local days back from 3 March, from local midnight: 25 Feb 00:00 Cairo.
    assert summary["period_start"] == "2027-02-24T22:00:00Z"
    assert summary["period_end"] == "2027-03-03T09:00:00Z"
    # Medication: 1 Mar 08:00 taken, 1 Mar 20:00 not recorded (39 h ago), 2 Mar 08:00
    # skipped, 2 Mar 20:00 due (15 h ago), 3 Mar 08:00 due (3 h ago). Reminder: 1 Mar 12:00
    # taken, 2 Mar 12:00 due (23 h ago); 3 Mar 12:00 is still to come, so not listed.
    assert summary["totals"] == {"taken": 2, "skipped": 1, "not_recorded": 1, "due": 3}
    by_source = {item["source_type"]: item for item in summary["by_source"]}
    assert {
        k: by_source["doctor_medication"][k] for k in ("taken", "skipped", "not_recorded", "due")
    } == {
        "taken": 1,
        "skipped": 1,
        "not_recorded": 1,
        "due": 2,
    }
    assert by_source["personal_reminder"]["verification"] == "patient_reported_unverified"
    times = [item["scheduled_at"] for item in summary["items"]]
    assert times == sorted(times, reverse=True)  # newest first
    assert len(times) == 7


def test_doctor_sees_only_shared_reminders_and_the_read_is_audited(
    care, medication, reminder, monkeypatch, db_session
):
    answer_at(care, monkeypatch, reminder, utc(2027, 3, 1, 10), "taken")
    at(monkeypatch, utc(2027, 3, 2, 12))

    private = care.call(care.doctor, "GET", "/adherence").json()
    assert {item["source_type"] for item in private["by_source"]} == {"doctor_medication"}

    care.call(
        care.patient,
        "PATCH",
        f"/api/v1/personal-reminders/{reminder['id']}",
        json={"shared_with_doctors": True},
    )
    shared = care.call(care.other_doctor, "GET", "/adherence").json()
    reminder_rows = [
        row for row in shared["by_source"] if row["source_type"] == "personal_reminder"
    ]
    assert reminder_rows[0]["verification"] == "patient_reported_unverified"
    assert reminder_rows[0]["taken"] == 1

    viewed = audit_events(db_session, action="record.viewed", resource_id=care.patient.user.id)
    # Prescribing ran a safety check, which reads the allergies (ADR-034): not this read.
    viewed = [row for row in viewed if row.details.get("via") != "safety_check"]
    assert [(row.actor_id, row.details["section"]) for row in viewed] == [
        (care.doctor.user.id, "adherence"),
        (care.other_doctor.user.id, "adherence"),
    ]


def test_30_day_summary_and_invalid_period(care, medication, monkeypatch):
    at(monkeypatch, utc(2027, 3, 3, 9))
    assert care.call(care.patient, "GET", "/adherence", params={"days": 30}).status_code == 200
    assert care.call(care.patient, "GET", "/adherence", params={"days": 14}).status_code == 422


def test_empty_summary(care, monkeypatch):
    at(monkeypatch, utc(2027, 3, 3, 9))
    summary = care.call(care.patient, "GET", "/adherence").json()
    assert summary["totals"] == {"taken": 0, "skipped": 0, "not_recorded": 0, "due": 0}
    assert summary["by_source"] == summary["items"] == []
