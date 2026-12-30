"""M8 Patient progress (FR-026; ADR-031 amendment): weekly adherence, pain over time and
events, each part only within the caller's consent scopes, and the physiotherapist's
referral-only view. Set-up from tests/rehab_setup.py (clock in March 2027, Cairo)."""

import uuid
from datetime import timedelta

import pytest

from app.core.scopes import ALL_SCOPES, Scope
from app.modules.medications.models import MedicationAdherenceLog
from tests.conftest import audit_events, denials, prescribe
from tests.rehab_setup import FIRST, NOW, build, set_clock

R = "/api/v1/referrals"
SCHEDULE = {"kind": "fixed_times", "times": ["08:00"], "start_date": "2027-03-01"}
LATER = NOW + timedelta(days=10)  # 07:00 in Cairo on 11 March


@pytest.fixture
def env(client, create_user, create_doctor, make_relationship, db_session, monkeypatch):
    env = build(client, create_user, create_doctor, make_relationship, db_session, monkeypatch)
    pid = env.patient.user.id
    saved = prescribe(
        client,
        env.doctor,
        pid,
        {"entered_name": "Synthetic Drug A", "dosage": "5 mg", "schedule": SCHEDULE},
    )
    assert saved.status_code == 201, saved.text
    env.medication_id = saved.json()["id"]
    base = f"/api/v1/patients/{pid}/medications/{env.medication_id}"
    assert env.call(env.doctor, "PATCH", base, json={"dosage": "10 mg"}).status_code == 200

    def answer(day: int, response: str) -> None:
        at = FIRST + timedelta(days=day - 1)
        db_session.add(
            MedicationAdherenceLog(
                patient_id=pid,
                doctor_medication_id=env.medication_id,
                scheduled_at=at,
                response=response,
                responded_at=at + timedelta(minutes=5),
                client_operation_id=uuid.uuid4(),
                schedule_version=1,
            )
        )
        db_session.flush()

    for day, response in ((1, "taken"), (2, "taken"), (3, "skipped"), (9, "taken")):
        answer(day, response)

    env.rid = env.referral("accepted")
    exercise_id = env.exercise_ids(env.rid)[0]
    set_clock(monkeypatch, FIRST + timedelta(minutes=10))
    assert env.answer(exercise_id, pain_level=8, difficulty="hard").status_code == 201
    set_clock(monkeypatch, FIRST + timedelta(days=1, minutes=10))
    assert env.answer(exercise_id, FIRST + timedelta(days=1), pain_level=4).status_code == 201
    report = env.call(env.physio, "POST", f"{R}/{env.rid}/reports", json={"summary": "Week 1"})
    assert report.status_code == 201
    set_clock(monkeypatch, LATER)
    return env


def progress(env, who, url=None):
    return env.call(who, "GET", url or f"/api/v1/patients/{env.patient.user.id}/progress")


def test_doctor_with_both_scopes_sees_every_part(env, db_session):
    response = progress(env, env.doctor)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["shared"] == {"medications": True, "rehabilitation": True, "medical_records": True}

    weeks = body["adherence"]
    assert len(weeks) == 8
    assert (weeks[-1]["week_start"], weeks[-1]["week_end"]) == ("2027-03-05", "2027-03-11")
    # 1–4 March: taken, taken, skipped, not recorded -> 2 of 3 answered = 66%.
    assert {k: weeks[-2][k] for k in ("taken", "skipped", "not_recorded", "taken_percent")} == {
        "taken": 2,
        "skipped": 1,
        "not_recorded": 1,
        "taken_percent": 66,
    }
    # 5–10 March: one taken, four not recorded, 10 March still due (under 24 hours).
    assert (weeks[-1]["taken"], weeks[-1]["not_recorded"], weeks[-1]["taken_percent"]) == (
        1,
        4,
        100,
    )
    assert all(w["taken_percent"] is None for w in weeks[:-2])  # nothing answered

    assert [(p["pain_level"], p["exercise_name"]) for p in body["pain"]] == [
        (8, "Sit to stand"),
        (4, "Sit to stand"),
    ]

    kinds = {e["kind"] for e in body["events"]}
    assert {
        "medication_added",
        "medication_changed",
        "referral_sent",
        "referral_accepted",
        "report_added",
    } <= kinds
    added = next(e for e in body["events"] if e["kind"] == "medication_added")
    assert (added["label"], added["actor_name"]) == ("Synthetic Drug A", "Dr. Referrer")
    accepted = next(e for e in body["events"] if e["kind"] == "referral_accepted")
    assert accepted["actor_name"] == "PT Chosen"
    times = [e["at"] for e in body["events"]]
    assert times == sorted(times, reverse=True)

    rows = audit_events(db_session, resource_id=env.patient.user.id, actor_id=env.doctor.user.id)
    assert rows[-1].details.get("section") == "progress"


def test_stopping_a_medication_is_an_event(env):
    url = f"/api/v1/patients/{env.patient.user.id}/medications/{env.medication_id}/stop"
    assert env.call(env.doctor, "POST", url, json={"reason": "Finished"}).status_code == 200
    kinds = [e["kind"] for e in progress(env, env.doctor).json()["events"]]
    assert "medication_stopped" in kinds


def test_doctor_without_rehabilitation_sees_no_rehabilitation_part(env):
    body = progress(env, env.no_scope_doctor).json()
    assert body["shared"] == {"medications": True, "rehabilitation": False, "medical_records": True}
    assert body["pain"] is None
    assert body["adherence"] is not None
    assert all(e["kind"].startswith("medication_") for e in body["events"])


def test_doctor_without_medications_sees_no_adherence(env, client, db_session):
    client.put(
        f"/api/v1/relationships/{env.relationship.id}/consents",
        json={"scopes": [s for s in ALL_SCOPES if s != Scope.MEDICATIONS]},
        headers={"Authorization": f"Bearer {env.patient.access_token}"},
    )
    body = progress(env, env.doctor).json()
    assert body["shared"] == {"medications": False, "rehabilitation": True, "medical_records": True}
    assert body["adherence"] is None
    assert not any(e["kind"].startswith("medication_") for e in body["events"])
    assert body["pain"]


def test_doctor_with_no_scopes_gets_an_empty_screen_not_an_error(env, client):
    client.put(
        f"/api/v1/relationships/{env.relationship.id}/consents",
        json={"scopes": []},
        headers={"Authorization": f"Bearer {env.patient.access_token}"},
    )
    body = progress(env, env.doctor).json()
    assert body["adherence"] is None and body["pain"] is None and body["events"] == []


def test_patient_sees_their_own_progress(env):
    body = progress(env, env.patient).json()
    assert body["shared"] == {"medications": True, "rehabilitation": True, "medical_records": True}
    assert body["mind"] is None  # the mind-exercise trend is never shown to the patient


def test_unrelated_doctor_and_physiotherapist_are_refused(env, create_doctor, audit_session):
    stranger = create_doctor(full_name="Dr. Stranger")
    for who, reason in (
        (stranger, "no_active_relationship"),
        (env.physio, "physiotherapist_patient_endpoint"),
        (env.other_patient, "not_own_record"),
    ):
        assert progress(env, who).status_code == 403
        rows = denials(audit_session, who.user.id)
        assert [r.details["reason"] for r in rows] == [reason]


# --- the physiotherapist's view through the referral ----------------------------------------


def test_physiotherapist_sees_only_the_rehabilitation_parts_of_their_referral(env, db_session):
    response = progress(env, env.physio, f"{R}/{env.rid}/progress")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["shared"] == {
        "medications": False,
        "rehabilitation": True,
        "medical_records": False,
    }
    assert body["adherence"] is None  # never medication adherence (ADR-031)
    assert body["mind"] is None  # never the mind-exercise trend (ADR-039)
    assert len(body["pain"]) == 2
    kinds = {e["kind"] for e in body["events"]}
    assert kinds == {"referral_sent", "referral_accepted", "report_added"}
    assert "Synthetic Drug A" not in response.text
    rows = audit_events(db_session, resource_id=env.rid, actor_id=env.physio.user.id)
    assert rows[-1].details.get("section") == "progress"


def test_other_referrals_of_the_patient_stay_hidden(env):
    second = env.create(physio_session=env.other_physio)
    assert second.status_code == 201
    body = progress(env, env.physio, f"{R}/{env.rid}/progress").json()
    assert {e["referral_id"] for e in body["events"]} == {env.rid}


def test_physiotherapist_needs_an_accepted_referral(env, audit_session):
    # Pending: a second referral, to another physiotherapist, consented but not accepted.
    pending = env.create(physio_session=env.other_physio).json()["id"]
    env.call(env.patient, "POST", f"{R}/{pending}/consent", json={"document_ids": []})
    assert progress(env, env.other_physio, f"{R}/{pending}/progress").status_code == 403
    # Completed: the plan and reports stay readable, the progress screen does not.
    env.call(env.physio, "POST", f"{R}/{env.rid}/plan/complete", json={})
    assert progress(env, env.physio, f"{R}/{env.rid}/progress").status_code == 403
    for who in (env.other_physio, env.physio):
        reason = denials(audit_session, who.user.id)[-1].details["reason"]
        assert reason == "referral_view_too_limited"


@pytest.mark.parametrize("caller", ["other_physio", "doctor", "patient", "other_patient"])
def test_referral_progress_is_for_its_physiotherapist_only(env, audit_session, caller):
    who = getattr(env, caller)
    assert progress(env, who, f"{R}/{env.rid}/progress").status_code == 403
    assert len(denials(audit_session, who.user.id)) == 1


@pytest.mark.parametrize(
    "path", ["/api/v1/patients/{pid}/progress", "/api/v1/referrals/{pid}/progress"]
)
def test_progress_needs_a_signed_in_user(client, path):
    assert client.get(path.format(pid=uuid.uuid4())).status_code == 401
