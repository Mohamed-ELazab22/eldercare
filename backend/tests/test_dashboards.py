"""M8 home dashboards (FR-067, FR-068, AC-08; ADR-031): who is listed, by which rule, and
that each role sees only what it may see. The clock is set to fixed moments in March
2027 (Cairo is UTC+2)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core import clock
from app.core.scopes import ALL_SCOPES, Scope
from app.modules.medications.models import MedicationAdherenceLog
from tests.conftest import audit_events, auth_header, denials, prescribe
from tests.rehab_setup import build, set_clock

D = "/api/v1/dashboard"
session_meds: dict = {}  # patient id -> medication id, filled by the ward fixture
SCHEDULE = {"kind": "fixed_times", "times": ["08:00", "20:00"], "start_date": "2027-03-01"}
START = datetime(2027, 3, 1, 0, tzinfo=UTC)
NOW = datetime(2027, 3, 7, 10, tzinfo=UTC)  # 12:00 in Cairo on day 7


def dose(day: int, evening: bool = False) -> datetime:
    """The 08:00 (or 20:00) Cairo dose of March `day`, in UTC."""
    return datetime(2027, 3, day, 18 if evening else 6, tzinfo=UTC)


def answer(db_session, patient_id, medication_id, at: datetime, response: str) -> None:
    db_session.add(
        MedicationAdherenceLog(
            patient_id=patient_id,
            doctor_medication_id=medication_id,
            scheduled_at=at,
            response=response,
            responded_at=at + timedelta(minutes=5),
            client_operation_id=uuid.uuid4(),
            schedule_version=1,
        )
    )
    db_session.flush()


@pytest.fixture
def ward(client, create_user, create_doctor, make_relationship, db_session, monkeypatch):
    """One doctor and four patients:
    low: 3 taken, 3 skipped (50%), today's 08:00 not answered;
    fine: every dose taken; silent: nothing answered; private: no medications scope."""
    monkeypatch.setattr(clock, "now", lambda: START)
    doctor = create_doctor(full_name="Dr. Board")
    people = {}
    meds = {}
    for name in ("low", "fine", "silent", "private"):
        session = create_user(role="patient", full_name=f"Patient {name}")
        scopes = (
            [s for s in ALL_SCOPES if s != Scope.MEDICATIONS] if name == "private" else ALL_SCOPES
        )
        make_relationship(session.user.id, doctor.user.id, scopes)
        people[name] = session
        if name != "private":
            saved = prescribe(
                client,
                doctor,
                session.user.id,
                {"entered_name": "Synthetic Drug A", "dosage": "5 mg", "schedule": SCHEDULE},
            )
            assert saved.status_code == 201, saved.text
            meds[name] = saved.json()["id"]
    low, fine = people["low"], people["fine"]
    for day in (1, 2, 3):
        answer(db_session, low.user.id, meds["low"], dose(day), "taken")
        answer(db_session, low.user.id, meds["low"], dose(day, True), "skipped")
    for day in range(1, 7):
        for evening in (False, True):
            answer(db_session, fine.user.id, meds["fine"], dose(day, evening), "taken")
    answer(db_session, fine.user.id, meds["fine"], dose(7), "taken")
    monkeypatch.setattr(clock, "now", lambda: NOW)
    for name, session in people.items():
        session_meds[session.user.id] = meds.get(name)
    return doctor, people


def get(client, session, path):
    return client.get(f"{D}{path}", headers=auth_header(session.access_token))


def test_doctor_sees_low_adherence_then_unanswered_doses_today(client, ward, db_session):
    doctor, people = ward
    response = get(client, doctor, "/doctor")
    assert response.status_code == 200, response.text
    body = response.json()

    assert [
        (p["full_name"], p["taken"], p["skipped"], p["taken_percent"])
        for p in body["low_adherence"]
    ] == [("Patient low", 3, 3, 50)]
    # Not Recorded is shown but never counted: days 4-6 had no answers; the dose of day 6
    # at 20:00 is less than 24 hours old, so it is still due, not Not Recorded.
    assert body["low_adherence"][0]["not_recorded"] == 5
    assert [(p["full_name"], p["unanswered"]) for p in body["unanswered_today"]] == [
        ("Patient low", 1),
        ("Patient silent", 1),
    ]
    assert body["unanswered_today"][0]["earliest_at"] == "2027-03-07T06:00:00Z"
    assert body["patients"] == 4
    assert body["patients_not_sharing_medications"] == 1
    # The patients who appear are audited as read; the others are not.
    for name in ("low", "silent"):
        rows = audit_events(db_session, resource_id=people[name].user.id, actor_id=doctor.user.id)
        assert [r.details.get("section") for r in rows][-1] == "dashboard"
    # Prescribing ran a safety check, which reads the allergies (ADR-034); only
    # the dashboard's own reads matter here.
    fine = audit_events(db_session, resource_id=people["fine"].user.id, actor_id=doctor.user.id)
    assert [r for r in fine if r.details.get("via") != "safety_check"] == []


def test_seventy_percent_is_not_low_and_sixty_nine_is(client, ward, db_session, monkeypatch):
    doctor, people = ward
    silent = people["silent"]
    # 7 taken, 3 skipped = 70%: not low.
    for day in range(1, 6):
        answer(db_session, silent.user.id, session_meds[silent.user.id], dose(day), "taken")
    for day in (1, 2):
        answer(db_session, silent.user.id, session_meds[silent.user.id], dose(day, True), "taken")
    for day in (3, 4, 5):
        answer(db_session, silent.user.id, session_meds[silent.user.id], dose(day, True), "skipped")
    names = [p["full_name"] for p in get(client, doctor, "/doctor").json()["low_adherence"]]
    assert "Patient silent" not in names
    # One more skipped: 7 of 11 = 63%: low.
    answer(db_session, silent.user.id, session_meds[silent.user.id], dose(6), "skipped")
    names = [p["full_name"] for p in get(client, doctor, "/doctor").json()["low_adherence"]]
    assert "Patient silent" in names


def test_old_answers_fall_out_of_the_seven_days(client, ward, monkeypatch):
    doctor, _ = ward
    monkeypatch.setattr(clock, "now", lambda: NOW + timedelta(days=7))
    body = get(client, doctor, "/doctor").json()
    assert body["low_adherence"] == []  # the skipped doses are older than 7 days now


def test_revoked_medications_scope_hides_the_patient(client, ward, db_session):
    doctor, people = ward
    from sqlalchemy import select

    from app.modules.care.models import CareRelationship

    relationship = db_session.scalar(
        select(CareRelationship).where(CareRelationship.patient_id == people["low"].user.id)
    )
    client.put(
        f"/api/v1/relationships/{relationship.id}/consents",
        json={"scopes": ["medical_records"]},
        headers=auth_header(people["low"].access_token),
    )
    body = get(client, doctor, "/doctor").json()
    assert all(p["full_name"] != "Patient low" for p in body["low_adherence"])
    assert all(p["full_name"] != "Patient low" for p in body["unanswered_today"])
    assert body["patients_not_sharing_medications"] == 2


def test_another_doctor_sees_none_of_these_patients(client, ward, create_doctor):
    stranger = create_doctor(full_name="Dr. Stranger")
    body = get(client, stranger, "/doctor").json()
    assert body == {
        "low_adherence": [],
        "unanswered_today": [],
        "patients": 0,
        "patients_not_sharing_medications": 0,
    }


# --- physiotherapist ---------------------------------------------------------------------


@pytest.fixture
def env(client, create_user, create_doctor, make_relationship, db_session, monkeypatch):
    return build(client, create_user, create_doctor, make_relationship, db_session, monkeypatch)


def test_physiotherapist_sees_high_pain_then_quiet_plans(env, client, monkeypatch):
    from tests.rehab_setup import FIRST
    from tests.rehab_setup import NOW as REHAB_NOW

    rid = env.referral("accepted")
    exercise_id = env.exercise_ids(rid)[0]
    set_clock(monkeypatch, FIRST + timedelta(minutes=10))
    assert env.answer(exercise_id, pain_level=8, difficulty="hard").status_code == 201
    set_clock(monkeypatch, FIRST + timedelta(days=1, minutes=10))
    assert env.answer(exercise_id, FIRST + timedelta(days=1), pain_level=3).status_code == 201

    body = get(client, env.physio, "/physiotherapist").json()
    assert [
        (a["exercise_name"], a["pain_level"], a["patient_name"]) for a in body["high_pain"]
    ] == [("Sit to stand", 8, "Patient Rehab")]
    assert body["no_answers"] == []
    assert body["accepted_referrals"] == 1

    # Four days later, still no new answer: the plan is listed; the pain is older than 7
    # days a week later.
    set_clock(monkeypatch, FIRST + timedelta(days=5))
    quiet = get(client, env.physio, "/physiotherapist").json()["no_answers"]
    assert [(q["referral_id"], q["plan_title"]) for q in quiet] == [(rid, "Knee plan")]
    last = datetime.fromisoformat(quiet[0]["last_answer_at"])
    assert last == FIRST + timedelta(days=1, minutes=10)
    set_clock(monkeypatch, FIRST + timedelta(days=9))
    assert get(client, env.physio, "/physiotherapist").json()["high_pain"] == []
    assert REHAB_NOW < FIRST


def test_new_plan_is_not_quiet_before_three_days(env, client, monkeypatch):
    from tests.rehab_setup import NOW as REHAB_NOW

    env.referral("accepted")
    set_clock(monkeypatch, REHAB_NOW + timedelta(days=2))
    assert get(client, env.physio, "/physiotherapist").json()["no_answers"] == []
    set_clock(monkeypatch, REHAB_NOW + timedelta(days=3, hours=2))
    assert len(get(client, env.physio, "/physiotherapist").json()["no_answers"]) == 1


def test_only_accepted_referrals_of_this_physiotherapist(env, client, monkeypatch):
    from tests.rehab_setup import NOW as REHAB_NOW

    env.referral("pending")
    set_clock(monkeypatch, REHAB_NOW + timedelta(days=5))
    body = get(client, env.physio, "/physiotherapist").json()
    assert body == {"high_pain": [], "no_answers": [], "accepted_referrals": 0}
    assert get(client, env.other_physio, "/physiotherapist").json()["accepted_referrals"] == 0


# --- who may call what ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "allowed"), [("/doctor", "doctor"), ("/physiotherapist", "physiotherapist")]
)
@pytest.mark.parametrize("role", ["patient", "doctor", "physiotherapist"])
def test_each_dashboard_is_for_its_role_only(
    client, create_user, audit_session, path, allowed, role
):
    session = create_user(role=role)
    response = get(client, session, path)
    if role == allowed:
        assert response.status_code == 200
    else:
        assert response.status_code == 403
        assert len(denials(audit_session, session.user.id)) == 1


@pytest.mark.parametrize("path", ["/doctor", "/physiotherapist"])
def test_dashboards_need_a_signed_in_user(client, path):
    assert client.get(f"{D}{path}").status_code == 401
