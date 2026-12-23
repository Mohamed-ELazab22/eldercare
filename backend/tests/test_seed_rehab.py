"""python -m app.seed_rehab: the M6 demo story (M6 decision 7, point K)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app import seed_demo, seed_rehab
from app.core import clock
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.care.models import CareRelationship, ConsentRecord
from app.modules.rehab.models import ExerciseAdherenceLog, Referral
from app.seed_records import PATIENT_EMAIL, SeedError
from app.seed_rehab import DOCTOR2_EMAIL, PHYSIO1_EMAIL
from tests.conftest import audit_events, auth_header

PASSWORD = "demo-password-for-tests"
# 14:00 in Cairo: three occurrences a day, so 7 days give about 21.
MOMENT = datetime(2027, 3, 10, 12, 0, tzinfo=UTC)


@pytest.fixture
def demo(empty_demo, monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: MOMENT)
    seed_demo.seed(empty_demo, PASSWORD)
    return empty_demo


def _id(db, email):
    return db.scalar(select(User.id).where(User.email == email))


def test_adds_the_story_once(demo):
    added = seed_rehab.seed_rehab(demo)
    assert added["accepted referral"] == 1 and added["exercises"] == 3
    assert added["care relationship (rehabilitation scope)"] == 1
    assert added["answers"] + added["occurrences without an answer"] == 21

    referral = demo.scalar(select(Referral).where(Referral.patient_id == _id(demo, PATIENT_EMAIL)))
    assert referral.status == "accepted"
    assert referral.doctor_id == _id(demo, DOCTOR2_EMAIL)
    assert referral.physiotherapist_id == _id(demo, PHYSIO1_EMAIL)

    logs = demo.scalars(select(ExerciseAdherenceLog)).all()
    painful = [log for log in logs if log.pain_level is not None and log.pain_level >= 7]
    assert len(painful) == 2
    assert all(log.response == "completed" for log in painful)
    assert {log.response for log in logs} == {"completed", "skipped"}

    assert seed_rehab.seed_rehab(demo) == {}  # second run adds nothing


def test_link_has_only_the_rehabilitation_scope(demo):
    seed_rehab.seed_rehab(demo)
    relationship = demo.scalar(
        select(CareRelationship).where(
            CareRelationship.patient_id == _id(demo, PATIENT_EMAIL),
            CareRelationship.doctor_id == _id(demo, DOCTOR2_EMAIL),
        )
    )
    scopes = demo.scalars(
        select(ConsentRecord.scope).where(ConsentRecord.relationship_id == relationship.id)
    ).all()
    assert scopes == [Scope.REHABILITATION]


def test_refuses_an_existing_link_without_the_scope(demo, make_relationship):
    make_relationship(_id(demo, PATIENT_EMAIL), _id(demo, DOCTOR2_EMAIL), [Scope.MEDICATIONS])
    with pytest.raises(SeedError, match="rehabilitation scope"):
        seed_rehab.seed_rehab(demo)


def test_writes_no_audit_rows(demo):
    seed_rehab.seed_rehab(demo)
    assert audit_events(demo, actor_id=_id(demo, DOCTOR2_EMAIL)) == []
    assert audit_events(demo, actor_id=_id(demo, PHYSIO1_EMAIL)) == []


def test_story_is_visible_through_the_api(demo, client):
    seed_rehab.seed_rehab(demo)
    login = client.post(
        "/api/v1/auth/login", json={"email": PHYSIO1_EMAIL, "password": PASSWORD}
    ).json()
    headers = auth_header(login["access_token"])
    [item] = client.get("/api/v1/referrals", headers=headers).json()["items"]
    assert item["view"] == "full"
    week = client.get(f"/api/v1/referrals/{item['id']}/plan/occurrences?days=7", headers=headers)
    assert sum(1 for o in week.json()["items"] if o["high_pain"]) == 2
