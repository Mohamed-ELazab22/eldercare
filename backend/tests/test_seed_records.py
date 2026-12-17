"""python -m app.seed_records: synthetic M3 records for patient1 (M3 decision 10)."""

import filetype
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from app import seed_demo, seed_records
from app.modules.auth.models import User
from app.modules.records.models import MedicalDocument, VitalSign
from tests.conftest import auth_header


@pytest.fixture
def demo(empty_demo):
    seed_demo.seed(empty_demo, "demo-password-for-tests")
    return empty_demo


def _patient_id(db):
    return db.scalar(select(User.id).where(User.email == seed_records.PATIENT_EMAIL))


def test_adds_records_once(demo, storage, storage_root):
    added = seed_records.seed_records(demo, storage)

    assert added["vital signs"] > 60
    assert added["documents"] == 1
    patient_id = _patient_id(demo)
    count = select(func.count()).select_from(VitalSign).where(VitalSign.patient_id == patient_id)
    assert demo.scalar(count) == added["vital signs"]
    assert len(list(storage_root.iterdir())) == 1

    assert seed_records.seed_records(demo, storage) == {}  # second run adds nothing
    assert demo.scalar(count) == added["vital signs"]
    assert len(list(storage_root.iterdir())) == 1


def test_the_document_is_a_real_pdf(demo, storage):
    seed_records.seed_records(demo, storage)
    document = demo.scalar(
        select(MedicalDocument).where(MedicalDocument.patient_id == _patient_id(demo))
    )
    data = storage.read(document.storage_key)
    assert filetype.guess(data).mime == "application/pdf"
    assert b"synthetic data" in data
    assert data.endswith(b"%%EOF\n")


def test_patient_sees_the_chart_data(client, demo, storage):
    seed_records.seed_records(demo, storage)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": seed_records.PATIENT_EMAIL, "password": "demo-password-for-tests"},
    ).json()
    response = client.get(
        f"/api/v1/patients/{login['user']['id']}/vitals",
        params={"vital_type": "blood_pressure", "days": 30},
        headers=auth_header(login["access_token"]),
    )
    assert response.status_code == 200
    assert response.json()["total"] >= 10


def test_needs_the_demo_users(empty_demo, storage):
    with pytest.raises(seed_records.SeedError, match="seed_demo"):
        seed_records.seed_records(empty_demo, storage)


def test_refuses_in_production(monkeypatch):
    class Production:
        environment = "production"
        seed_demo_password = SecretStr("x" * 10)

    monkeypatch.setattr(seed_records, "get_settings", Production)
    with pytest.raises(SystemExit) as exit_info:
        seed_records.main()
    assert "production" in str(exit_info.value.code)
