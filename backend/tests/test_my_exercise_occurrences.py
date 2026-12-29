"""The patient's own exercise occurrences (M12, ADR-038): the source of the phone's
exercise reminders and the assistant's "coming up" sentence."""

import pytest

from tests.rehab_setup import FIRST, build, days

URL = "/api/v1/me/exercise-occurrences"
RANGE = {"from": "2027-03-01T00:00:00Z", "to": "2027-03-04T00:00:00Z"}


@pytest.fixture
def env(client, create_user, create_doctor, make_relationship, db_session, monkeypatch):
    return build(client, create_user, create_doctor, make_relationship, db_session, monkeypatch)


def mine(env, who=None, params=RANGE):
    response = env.call(who or env.patient, "GET", URL, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_an_accepted_plan_gives_each_occurrence_in_the_range(env):
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    body = mine(env)
    assert body["timezone"] == "Africa/Cairo"
    assert [i["scheduled_at"] for i in body["items"]] == [
        (FIRST + days(n)).isoformat().replace("+00:00", "Z") for n in range(3)
    ]
    first = body["items"][0]
    assert (first["exercise_id"], first["referral_id"]) == (exercise_id, rid)
    assert (first["name"], first["status"]) == ("Sit to stand", "due")


def test_an_answer_shows_in_the_status(env):
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    assert env.answer(exercise_id).status_code == 201
    assert mine(env)["items"][0]["status"] == "completed"


@pytest.mark.parametrize("state", ["pending", "awaiting_patient_consent", "completed"])
def test_no_reminders_without_an_active_plan_of_an_accepted_referral(env, state):
    env.referral(state)
    assert mine(env)["items"] == []


def test_another_patient_sees_only_their_own(env):
    env.referral("accepted")
    assert mine(env, who=env.other_patient)["items"] == []


@pytest.mark.parametrize(
    "params",
    [
        {"from": "2027-03-04T00:00:00Z", "to": "2027-03-01T00:00:00Z"},
        {"from": "2027-03-01T00:00:00Z", "to": "2027-04-10T00:00:00Z"},
    ],
)
def test_the_range_is_checked(env, params):
    response = env.call(env.patient, "GET", URL, params=params)
    assert response.status_code == 422
