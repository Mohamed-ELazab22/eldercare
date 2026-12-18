"""python -m app.seed_medications: synthetic M4 data for patient1 (M4 decision 9)."""

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from app import seed_demo, seed_medications
from app.modules.auth.models import User
from app.modules.medications.models import MedicationAdherenceLog
from app.seed_records import DOCTOR_EMAIL, PATIENT_EMAIL
from tests.conftest import audit_events, auth_header

PASSWORD = "demo-password-for-tests"


@pytest.fixture
def demo(empty_demo):
    seed_demo.seed(empty_demo, PASSWORD)
    return empty_demo


def _patient_id(db):
    return db.scalar(select(User.id).where(User.email == PATIENT_EMAIL))


def test_adds_data_once(demo):
    added = seed_medications.seed_medications(demo)

    assert added["doctor medications"] == 2
    assert added["personal reminders"] == 2
    # 10 days of 5 doses a day (08:00, 20:00, 14:00, 21:00, 13:00), give or take the
    # current day; every 5th dose is left without an answer.
    assert 40 <= added["answers"] <= 45
    assert added["doses without an answer"] >= 9
    count = (
        select(func.count())
        .select_from(MedicationAdherenceLog)
        .where(MedicationAdherenceLog.patient_id == _patient_id(demo))
    )
    assert demo.scalar(count) == added["answers"]

    assert seed_medications.seed_medications(demo) == {}  # second run adds nothing
    assert demo.scalar(count) == added["answers"]
    assert audit_events(demo, resource_id=_patient_id(demo)) == []


def test_patient_sees_a_summary_with_all_three_counts(client, demo):
    seed_medications.seed_medications(demo)
    login = client.post(
        "/api/v1/auth/login", json={"email": PATIENT_EMAIL, "password": PASSWORD}
    ).json()
    headers = auth_header(login["access_token"])
    base = f"/api/v1/patients/{login['user']['id']}"

    summary = client.get(f"{base}/adherence", params={"days": 7}, headers=headers).json()
    totals = summary["totals"]
    assert totals["taken"] > 0 and totals["skipped"] > 0 and totals["not_recorded"] > 0
    assert {row["source_type"] for row in summary["by_source"]} == {
        "doctor_medication",
        "personal_reminder",
    }
    medications = client.get(f"{base}/medications", headers=headers).json()["items"]
    doctor_id = demo.scalar(select(User.id).where(User.email == DOCTOR_EMAIL))
    assert {m["prescriber"]["user_id"] for m in medications} == {str(doctor_id)}
    shared = [
        r
        for r in client.get("/api/v1/personal-reminders", headers=headers).json()["items"]
        if r["shared_with_doctors"]
    ]
    assert [r["medication_name"] for r in shared] == ["Vitamin D"]


def test_needs_the_demo_users(empty_demo):
    from app.seed_records import SeedError

    with pytest.raises(SeedError, match="seed_demo"):
        seed_medications.seed_medications(empty_demo)


def test_refuses_in_production(monkeypatch):
    class Production:
        environment = "production"
        seed_demo_password = SecretStr("x" * 10)

    monkeypatch.setattr(seed_medications, "get_settings", Production)
    with pytest.raises(SystemExit) as exit_info:
        seed_medications.main()
    assert "production" in str(exit_info.value.code)
