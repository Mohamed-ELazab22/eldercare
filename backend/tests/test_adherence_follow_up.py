"""M14 doctor follow-up list (FR-090–FR-094, AC-15; ADR-040): who is listed, "not enough
data", consent, roles, audit, and the reasons. The clock is fixed in March 2027 (Cairo is
UTC+2); today is 29 March, so the last 28 days are 1–28 March and the last 7 are 22–28."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core import clock
from app.core.scopes import ALL_SCOPES, Scope
from app.modules.adherence_risk import service
from app.modules.adherence_risk.service import RISK_DIRECTION, assess
from app.modules.medications.models import MedicationAdherenceLog
from tests.conftest import audit_events, auth_header, prescribe

URL = "/api/v1/dashboard/doctor/follow-up"
SCHEDULE = {"kind": "fixed_times", "times": ["08:00", "20:00"], "start_date": "2027-03-01"}
START = datetime(2027, 3, 1, 0, tzinfo=UTC)
NOW = datetime(2027, 3, 29, 10, tzinfo=UTC)
REASON_CODES = set(RISK_DIRECTION) | {"baseline_last_week"}


def dose(day: int, evening: bool) -> datetime:
    return datetime(2027, 3, day, 18 if evening else 6, tzinfo=UTC)


def answer(db, patient_id, medication_id, day, evening, response):
    at = dose(day, evening)
    db.add(
        MedicationAdherenceLog(
            patient_id=patient_id,
            doctor_medication_id=medication_id,
            scheduled_at=at,
            response=response,
            responded_at=at + timedelta(minutes=10),
            client_operation_id=uuid.uuid4(),
            schedule_version=1,
        )
    )


@pytest.fixture
def ward(client, create_user, create_doctor, make_relationship, db_session, monkeypatch):
    """One doctor and six patients, all on one medication at 08:00 and 20:00:
    dropping: everything taken until 7 March, then every evening dose skipped;
    dip: everything taken except the evening doses of the last week;
    steady: everything taken; quiet: only 3 doses answered in the last week;
    private: shares everything except medications; nomeds: no medication at all."""
    monkeypatch.setattr(clock, "now", lambda: START)
    doctor = create_doctor(full_name="Dr. Follow")
    people, meds, relationships = {}, {}, {}
    for name in ("dropping", "dip", "steady", "quiet", "private", "nomeds"):
        session = create_user(role="patient", full_name=f"Patient {name}")
        relationships[name] = make_relationship(session.user.id, doctor.user.id, ALL_SCOPES)
        people[name] = session
        if name in ("dropping", "dip", "steady", "quiet", "private"):
            saved = prescribe(
                client,
                doctor,
                session.user.id,
                {"entered_name": "Synthetic Drug A", "dosage": "5 mg", "schedule": SCHEDULE},
            )
            assert saved.status_code == 201, saved.text
            meds[name] = saved.json()["id"]
    for day in range(1, 29):
        for evening in (False, True):
            dropping = "skipped" if day >= 8 and evening else "taken"
            answer(db_session, people["dropping"].user.id, meds["dropping"], day, evening, dropping)
            dip = "skipped" if day >= 22 and evening else "taken"
            answer(db_session, people["dip"].user.id, meds["dip"], day, evening, dip)
            answer(db_session, people["steady"].user.id, meds["steady"], day, evening, "taken")
            answer(db_session, people["private"].user.id, meds["private"], day, evening, "skipped")
            if day < 22 or (day in (22, 23, 24) and not evening):
                answer(db_session, people["quiet"].user.id, meds["quiet"], day, evening, "taken")
    db_session.flush()
    # "private" stops sharing medications after the doctor prescribed.
    stopped = client.put(
        f"/api/v1/relationships/{relationships['private'].id}/consents",
        json={"scopes": [s for s in ALL_SCOPES if s != Scope.MEDICATIONS]},
        headers=auth_header(people["private"].access_token),
    )
    assert stopped.status_code == 200, stopped.text
    monkeypatch.setattr(clock, "now", lambda: NOW)
    return doctor, people, relationships


def get(client, session):
    return client.get(URL, headers=auth_header(session.access_token))


def by_name(body):
    return {p["full_name"]: p for p in body["patients"]}


def test_doctor_sees_levels_reasons_and_not_enough_data(client, ward):
    doctor, _, _ = ward
    response = get(client, doctor)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] in ("model", "baseline")
    listed = by_name(body)
    assert set(listed) == {"Patient dropping", "Patient quiet"}

    dropping = listed["Patient dropping"]
    assert dropping["status"] in ("higher", "moderate")
    assert 1 <= len(dropping["reasons"]) <= 3
    assert {r["code"] for r in dropping["reasons"]} <= REASON_CODES
    # 35 of 56 taken over 4 weeks (62.5%, shown as 62), 7 of 14 last week (50%).
    shares = {r["code"]: r["value"] for r in dropping["reasons"]}
    assert shares.get("taken_28d", 62) == 62 and shares.get("taken_7d", 50) == 50

    quiet = listed["Patient quiet"]
    assert quiet["status"] == "not_enough_data"
    # 28 March 20:00 is less than 24 hours old, still "due", so it is not counted yet.
    assert (quiet["answered"], quiet["total"]) == (3, 13)
    assert quiet["reasons"] == []
    # Listed in this order: levels first, then not enough data.
    assert [p["full_name"] for p in body["patients"]][-1] == "Patient quiet"


def test_listed_patients_are_audited_and_the_others_are_not(client, ward, db_session):
    doctor, people, _ = ward
    get(client, doctor)
    for name in ("dropping", "quiet"):
        rows = audit_events(db_session, resource_id=people[name].user.id, actor_id=doctor.user.id)
        assert rows[-1].details.get("section") == "follow_up"
    for name in ("dip", "steady", "private", "nomeds"):
        rows = audit_events(db_session, resource_id=people[name].user.id, actor_id=doctor.user.id)
        assert all(r.details.get("section") != "follow_up" for r in rows)


def test_revoking_medications_removes_the_patient(client, ward):
    doctor, people, relationships = ward
    client.put(
        f"/api/v1/relationships/{relationships['dropping'].id}/consents",
        json={"scopes": [s for s in ALL_SCOPES if s != Scope.MEDICATIONS]},
        headers=auth_header(people["dropping"].access_token),
    )
    assert "Patient dropping" not in by_name(get(client, doctor).json())


def test_one_bad_week_after_a_good_month_is_left_to_the_low_adherence_list(client, ward):
    """What the model learned from the synthetic data: most one-week dips there are hidden
    one-off events that recover, so a single bad week after a good month scores low. The
    doctor still sees that patient in the doctor home's low-adherence list (FR-067)."""
    doctor, _, _ = ward
    assert "Patient dip" not in by_name(get(client, doctor).json())
    home = client.get("/api/v1/dashboard/doctor", headers=auth_header(doctor.access_token))
    assert "Patient dip" in [p["full_name"] for p in home.json()["low_adherence"]]


def test_ended_relationship_removes_the_patient(client, ward, db_session):
    doctor, people, relationships = ward
    relationship = relationships["dropping"]
    relationship.status = "terminated"
    relationship.terminated_at = NOW
    relationship.terminated_by_id = people["dropping"].user.id
    db_session.flush()
    assert "Patient dropping" not in by_name(get(client, doctor).json())


def test_patient_and_physiotherapist_are_refused_and_other_doctor_sees_nothing(
    client, ward, create_user, create_doctor
):
    _, people, _ = ward
    assert get(client, people["dropping"]).status_code == 403
    physio = create_user(role="physiotherapist", full_name="Physio")
    assert get(client, physio).status_code == 403
    other = create_doctor(full_name="Dr. Other")
    assert get(client, other).json()["patients"] == []


def test_baseline_mode_uses_the_simple_rule_and_its_reason(client, ward, monkeypatch):
    doctor, _, _ = ward
    monkeypatch.setattr(service, "MODEL", {**service.MODEL, "mode": "baseline"})
    monkeypatch.setattr(service.assess, "__defaults__", (service.MODEL,))
    body = get(client, doctor).json()
    assert body["mode"] == "baseline"
    dropping = by_name(body)["Patient dropping"]
    assert dropping["status"] == "higher"
    assert dropping["reasons"] == [{"code": "baseline_last_week", "value": 50, "other": None}]


def test_a_feature_whose_weight_points_the_unexpected_way_is_never_a_reason():
    names = list(RISK_DIRECTION)
    model = {
        "mode": "model",
        "features": names,
        "mean": [0.0] * len(names),
        "scale": [1.0] * len(names),
        # Only "medicines_7d" has weight, and it points the unexpected way (fewer medicines
        # = more risk), so the sentence "N medicines on the schedule" would mislead.
        "coef": [-5.0 if n == "medicines_7d" else 0.0 for n in names],
        "intercept": 0.0,
        "threshold": 0.1,
        "higher": 0.5,
    }
    f = dict.fromkeys(names, 0.0) | {"taken_7d": 0.9, "medicines_7d": -1.0}
    level, reasons = assess(f, model)
    assert level == "higher"
    assert [r.code for r in reasons] == ["taken_7d"]  # the plain fallback, not medicines


def test_shipped_model_file_is_marked_synthetic():
    assert "synthetic" in service.MODEL["note"]
    assert service.MODEL["mode"] in ("model", "baseline")
    assert service.MODEL["threshold"] <= service.MODEL["higher"]
