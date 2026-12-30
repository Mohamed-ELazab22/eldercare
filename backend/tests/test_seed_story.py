"""python -m app.seed_story: the whole demo story in one command (M9)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app import seed_demo, seed_rehab, seed_story
from app.core import clock
from app.modules.food.models import FoodCheckin, FoodCheckinItem
from app.modules.instructions.models import Instruction
from app.modules.medications.common import patient_today
from app.modules.mind.models import MindExerciseResult
from app.modules.notifications.models import Notification
from app.seed_records import PATIENT_EMAIL, SeedError
from tests.test_seed_rehab import PASSWORD, _id

MOMENT = datetime(2027, 3, 10, 12, 0, tzinfo=UTC)


@pytest.fixture
def demo(empty_demo, monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: MOMENT)
    seed_demo.seed(empty_demo, PASSWORD)
    return empty_demo


def test_adds_one_delivered_instruction_once(demo):
    seed_rehab.seed_rehab(demo)
    assert seed_story.seed_instruction(demo) is True

    patient_id = _id(demo, PATIENT_EMAIL)
    instruction = demo.scalar(select(Instruction).where(Instruction.patient_id == patient_id))
    assert instruction.status == "approved" and instruction.recipient_role == "patient"
    told = demo.scalars(select(Notification).where(Notification.user_id == patient_id)).all()
    assert [n.type for n in told] == ["instruction_delivered"]

    assert seed_story.seed_instruction(demo) is False  # a second run adds nothing


def test_adds_earlier_food_days_once_and_leaves_today_open(demo):
    assert seed_story.seed_food(demo) is True
    patient_id = _id(demo, PATIENT_EMAIL)
    days = demo.scalars(select(FoodCheckin).where(FoodCheckin.patient_id == patient_id)).all()
    today = MOMENT.date()  # 14:00 in Cairo, the same date
    assert sorted((today - d.local_date).days for d in days) == [1, 2, 4, 5, 6]
    keys = demo.scalars(
        select(FoodCheckinItem.chip_key).where(FoodCheckinItem.checkin_id.in_([d.id for d in days]))
    ).all()
    assert "alcohol" not in keys and "leafy_greens" in keys
    assert seed_story.seed_food(demo) is False


def test_needs_the_demo_users(empty_demo):
    with pytest.raises(SeedError):
        seed_story.seed_instruction(empty_demo)


def test_refuses_in_production(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    seed_story.get_settings.cache_clear()
    try:
        with pytest.raises(SystemExit, match="production"):
            seed_story.main()
    finally:
        seed_story.get_settings.cache_clear()


def test_adds_earlier_mind_game_days_once_and_leaves_today_open(demo):
    assert seed_story.seed_mind(demo) is True
    patient = seed_story._user(demo, seed_story.PATIENT_EMAIL)
    rows = list(
        demo.scalars(select(MindExerciseResult).where(MindExerciseResult.patient_id == patient.id))
    )
    today = patient_today(demo, patient.id)
    days = {r.local_date for r in rows}
    assert today not in days  # left for the live demo
    assert len(days) == len(seed_story.MIND_DAYS)
    assert all(r.correct is None for r in rows if r.game in ("pairs", "calendar"))
    assert seed_story.seed_mind(demo) is False


def test_follow_up_demo_shows_higher_and_not_enough_data_once(demo):
    """Step 8 (M14): doctor2's follow-up section shows patient4 as Higher with reasons and
    patient5 as Not enough data, computed by the real service from the seeded answers."""
    from app.modules.adherence_risk.service import follow_up
    from app.seed_follow_up import PATIENT4_EMAIL, PATIENT5_EMAIL, seed_follow_up
    from app.seed_records import _user
    from app.seed_rehab import DOCTOR2_EMAIL

    added = seed_follow_up(demo)
    assert added["care links (medications only)"] == 2
    assert seed_follow_up(demo) == {}  # second run adds nothing

    listed = {p.patient_id: p for p in follow_up(demo, _user(demo, DOCTOR2_EMAIL)).patients}
    higher = listed[_user(demo, PATIENT4_EMAIL).id]
    assert higher.status == "higher"
    assert [r.code for r in higher.reasons][:1] == ["taken_28d"]
    assert 1 <= len(higher.reasons) <= 3
    quiet = listed[_user(demo, PATIENT5_EMAIL).id]
    assert quiet.status == "not_enough_data"
    assert quiet.answered == 2
