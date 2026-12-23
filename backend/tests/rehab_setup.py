"""Shared set-up for the M6 tests (referrals and rehabilitation).

build() makes one patient with:
- doctor: the referring doctor, all four scopes;
- other_doctor: a second related doctor with all four scopes (reads, may not act);
- no_scope_doctor: related, but without the rehabilitation scope;
- physio: the chosen physiotherapist (completed profile); other_physio: another one;
- other_patient; and one document of the patient (doc_id) and of the other patient.

The clock is fixed at NOW (07:00 in Cairo on 1 March 2027); the standard exercise is at
08:00 every day from that date, so its first occurrence is FIRST at 06:00 UTC.
"""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.core import clock
from app.core.scopes import ALL_SCOPES, Scope
from app.modules.profiles.models import ProviderProfile
from tests.conftest import auth_header

NOW = datetime(2027, 3, 1, 5, 0, tzinfo=UTC)
FIRST = datetime(2027, 3, 1, 6, 0, tzinfo=UTC)
SCHEDULE = {"kind": "fixed_times", "times": ["08:00"], "start_date": "2027-03-01"}
EXERCISE = {"name": "Sit to stand", "sets": 2, "repetitions": 10, "schedule": SCHEDULE}
PDF = b"%PDF-1.4\n% synthetic test document\n%%EOF\n"


def set_clock(monkeypatch, moment: datetime) -> None:
    monkeypatch.setattr(clock, "now", lambda: moment)


def build(client, create_user, create_doctor, make_relationship, db_session, monkeypatch):
    set_clock(monkeypatch, NOW)
    patient = create_user(role="patient", full_name="Patient Rehab")
    other_patient = create_user(role="patient", full_name="Other Patient")
    doctor = create_doctor(full_name="Dr. Referrer")
    other_doctor = create_doctor(full_name="Dr. Reader")
    no_scope_doctor = create_doctor(full_name="Dr. NoRehab")
    relationship = make_relationship(patient.user.id, doctor.user.id, ALL_SCOPES)
    make_relationship(patient.user.id, other_doctor.user.id, ALL_SCOPES)
    make_relationship(
        patient.user.id,
        no_scope_doctor.user.id,
        [s for s in ALL_SCOPES if s != Scope.REHABILITATION],
    )
    make_relationship(other_patient.user.id, doctor.user.id, ALL_SCOPES)

    def physiotherapist(name):
        session = create_user(role="physiotherapist", full_name=name)
        profile = db_session.get(ProviderProfile, session.user.id)
        profile.specialty = "geriatric"
        profile.demo_institution = "Demo Rehab Center"
        profile.profile_completed = True
        db_session.flush()
        return session

    physio = physiotherapist("PT Chosen")
    other_physio = physiotherapist("PT Other")

    def call(who, method, url, **kwargs):
        headers = auth_header(who.access_token) if who is not None else {}
        return client.request(method, url, headers=headers, **kwargs)

    def upload(who, patient_session):
        response = call(
            who,
            "POST",
            f"/api/v1/patients/{patient_session.user.id}/documents",
            data={"title": "Knee X-ray"},
            files={"file": ("x.pdf", PDF)},
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    env = SimpleNamespace(
        patient=patient,
        other_patient=other_patient,
        doctor=doctor,
        other_doctor=other_doctor,
        no_scope_doctor=no_scope_doctor,
        physio=physio,
        other_physio=other_physio,
        relationship=relationship,
        call=call,
    )
    env.doc_id = upload(patient, patient)
    env.other_doc_id = upload(other_patient, other_patient)

    def create(documents=(), physio_session=None, **extra):
        body = {
            "physiotherapist_id": str((physio_session or physio).user.id),
            "reason": "Knee replacement, needs strength work",
            "goals": "Walk 200 m",
            "precautions": "No deep squats",
            "document_ids": [str(d) for d in documents],
            **extra,
        }
        return call(doctor, "POST", f"/api/v1/patients/{patient.user.id}/referrals", json=body)

    def referral(state="pending", documents=None, exercises=1):
        """A referral moved to `state`: awaiting_patient_consent, pending, accepted (with a
        plan when exercises > 0), rejected, completed."""
        docs = [env.doc_id] if documents is None else documents
        created = create(docs)
        assert created.status_code == 201, created.text
        rid = created.json()["id"]
        if state == "awaiting_patient_consent":
            return rid
        r = call(patient, "POST", f"/api/v1/referrals/{rid}/consent", json={"document_ids": docs})
        assert r.status_code == 200, r.text
        if state == "pending":
            return rid
        if state == "rejected":
            r = call(physio, "POST", f"/api/v1/referrals/{rid}/reject", json={"reason": "Full"})
            assert r.status_code == 200, r.text
            return rid
        r = call(physio, "POST", f"/api/v1/referrals/{rid}/accept")
        assert r.status_code == 200, r.text
        if exercises:
            plan = {"title": "Knee plan", "exercises": [EXERCISE] * exercises}
            r = call(physio, "POST", f"/api/v1/referrals/{rid}/plan", json=plan)
            assert r.status_code == 201, r.text
        if state == "completed":
            r = call(physio, "POST", f"/api/v1/referrals/{rid}/plan/complete", json={})
            assert r.status_code == 200, r.text
        return rid

    def exercise_ids(rid):
        plan = call(patient, "GET", f"/api/v1/referrals/{rid}/plan").json()
        return [e["id"] for e in plan["exercises"]]

    def answer(exercise_id, scheduled_at=FIRST, response="completed", **extra):
        body = {
            "exercise_id": str(exercise_id),
            "scheduled_at": scheduled_at.isoformat(),
            "response": response,
            "client_operation_id": str(uuid.uuid4()),
            **extra,
        }
        return call(patient, "POST", "/api/v1/adherence/exercises", json=body)

    env.create = create
    env.referral = referral
    env.exercise_ids = exercise_ids
    env.answer = answer
    return env


def days(n: int) -> timedelta:
    return timedelta(days=n)
