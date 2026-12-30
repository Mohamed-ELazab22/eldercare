"""Daily mind exercises (M13, ADR-039).

What is checked:
- the patient saves one result per game per local day, only for today; a second play
  changes nothing; the patient's answers never carry a score back;
- each game's count is validated (counted games need it, practice games must not have it);
- the doctor sees the weekly trend on Patient progress only with `medical_records`;
  never the patient themself; after revocation it is gone at once;
- a day without a result is no data, and a week with fewer than 3 days played has no
  share-correct point.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.scopes import ALL_SCOPES, Scope
from app.modules.dashboard.progress import WEEKS
from app.modules.medications.common import patient_today
from app.modules.mind.models import MindExerciseResult
from app.modules.mind.service import weekly_trend
from tests.conftest import audit_events

ME = "/api/v1/me/mind-exercises"


def save(care, who=None, **body):
    return care.call(who or care.patient, "POST", ME, json=body)


def add(db, patient_id, day, game, items, correct):
    db.add(
        MindExerciseResult(
            patient_id=patient_id, local_date=day, game=game, items=items, correct=correct
        )
    )
    db.flush()


def first_day(db, patient_id):
    return patient_today(db, patient_id) - timedelta(days=7 * WEEKS - 1)


# --- the patient ------------------------------------------------------------------------


def test_today_starts_empty(care):
    response = care.call(care.patient, "GET", ME)
    assert response.status_code == 200
    assert response.json()["done_games"] == []


def test_saving_each_game_once(care, db_session):
    assert save(care, game="shopping_list", correct=3).status_code == 201
    assert save(care, game="pairs").status_code == 201
    assert save(care, game="money", correct=0).status_code == 201
    response = save(care, game="calendar")
    assert response.status_code == 201
    body = response.json()
    assert sorted(body["done_games"]) == ["calendar", "money", "pairs", "shopping_list"]
    assert set(body) == {"date", "done_games"}  # no score, no count comes back

    rows = {
        r.game: r
        for r in db_session.scalars(
            select(MindExerciseResult).where(MindExerciseResult.patient_id == care.patient.user.id)
        )
    }
    assert (rows["shopping_list"].items, rows["shopping_list"].correct) == (4, 3)
    assert (rows["money"].items, rows["money"].correct) == (3, 0)
    # Practice games store no count (decision D3): never a made-up "all correct".
    assert (rows["pairs"].items, rows["pairs"].correct) == (4, None)
    assert (rows["calendar"].items, rows["calendar"].correct) == (2, None)
    today = patient_today(db_session, care.patient.user.id)
    assert {r.local_date for r in rows.values()} == {today}


def test_a_second_play_the_same_day_changes_nothing(care, db_session):
    assert save(care, game="money", correct=1).status_code == 201
    again = save(care, game="money", correct=3)
    assert again.status_code == 200
    row = db_session.scalar(
        select(MindExerciseResult).where(MindExerciseResult.patient_id == care.patient.user.id)
    )
    assert row.correct == 1


def test_saving_is_audited_without_any_result(care, db_session):
    save(care, game="shopping_list", correct=2)
    rows = audit_events(db_session, actor_id=care.patient.user.id, action="mind_exercise.saved")
    assert len(rows) == 1
    assert not rows[0].details  # ids only, no count


@pytest.mark.parametrize(
    "body",
    [
        {"game": "shopping_list"},  # counted game without a count
        {"game": "shopping_list", "correct": 5},  # more than 4 items
        {"game": "money", "correct": 4},  # more than 3 items
        {"game": "money", "correct": -1},
        {"game": "pairs", "correct": 4},  # practice game with a count
        {"game": "calendar", "correct": 2},
        {"game": "digit_span"},  # not one of our games
        {"game": "money", "correct": 1, "local_date": "2026-01-01"},  # no backdating field
    ],
)
def test_invalid_results_are_refused(care, db_session, body):
    assert save(care, **body).status_code == 422
    assert not db_session.scalar(
        select(MindExerciseResult.id).where(MindExerciseResult.patient_id == care.patient.user.id)
    )


def test_doctors_cannot_save_results(care):
    assert save(care, care.doctor, game="pairs").status_code == 403


# --- the weekly trend ---------------------------------------------------------------------


def test_days_without_play_are_gaps_and_short_weeks_have_no_share(care, db_session):
    pid = care.patient.user.id
    first = first_day(db_session, pid)
    # Week 0: three days played, shopping 3/4 + money 3/3 + 2/3 + calendar (not counted).
    add(db_session, pid, first, "shopping_list", 4, 3)
    add(db_session, pid, first, "calendar", 2, None)
    add(db_session, pid, first + timedelta(days=2), "money", 3, 3)
    add(db_session, pid, first + timedelta(days=6), "money", 3, 2)
    # Week 1: two days only, one of them a bad day.
    add(db_session, pid, first + timedelta(days=7), "shopping_list", 4, 0)
    add(db_session, pid, first + timedelta(days=8), "pairs", 4, None)
    # Week 2: three days, practice games only.
    for d in (14, 15, 16):
        add(db_session, pid, first + timedelta(days=d), "pairs", 4, None)

    weeks = weekly_trend(db_session, pid, first, WEEKS)
    assert len(weeks) == WEEKS
    assert (weeks[0].days_played, weeks[0].correct_percent) == (3, 80)  # 8 of 10
    assert (weeks[1].days_played, weeks[1].correct_percent) == (2, None)  # under 3 days
    assert (weeks[2].days_played, weeks[2].correct_percent) == (3, None)  # nothing counted
    assert all(w.days_played == 0 and w.correct_percent is None for w in weeks[3:])
    assert weeks[0].week_end == first + timedelta(days=6)


def test_days_outside_the_eight_weeks_are_left_out(care, db_session):
    pid = care.patient.user.id
    first = first_day(db_session, pid)
    add(db_session, pid, first - timedelta(days=1), "money", 3, 3)
    assert sum(w.days_played for w in weekly_trend(db_session, pid, first, WEEKS)) == 0


# --- who sees the trend -------------------------------------------------------------------


def progress(care, who):
    response = care.call(who, "GET", "/progress")
    assert response.status_code == 200, response.text
    return response.json()


def test_doctor_with_medical_records_sees_the_trend(care, db_session):
    save(care, game="money", correct=2)
    body = progress(care, care.doctor)
    assert body["shared"]["medical_records"] is True
    assert len(body["mind"]) == WEEKS
    assert body["mind"][-1]["days_played"] == 1
    assert body["mind"][-1]["correct_percent"] is None  # one day: no share point


def test_doctor_without_medical_records_sees_no_trend(care, client, db_session):
    save(care, game="money", correct=2)
    client.put(
        f"/api/v1/relationships/{care.relationship.id}/consents",
        json={"scopes": [s for s in ALL_SCOPES if s != Scope.MEDICAL_RECORDS]},
        headers={"Authorization": f"Bearer {care.patient.access_token}"},
    )
    body = progress(care, care.doctor)
    assert body["shared"]["medical_records"] is False
    assert body["mind"] is None
    assert body["adherence"] is not None  # the other parts are unaffected


def test_the_patient_never_sees_the_trend(care):
    save(care, game="money", correct=0)
    assert progress(care, care.patient)["mind"] is None


def test_another_patient_has_their_own_day(care, create_user):
    other = create_user(role="patient", full_name="Patient Two")
    save(care, game="pairs")
    response = save(care, other, game="pairs")
    assert response.status_code == 201  # their own row, not this patient's
