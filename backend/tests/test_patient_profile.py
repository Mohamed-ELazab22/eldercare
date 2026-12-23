"""GET /patients/{patient_id}/profile: the basic profile (name, age, gender) for the patient
themself or a related doctor (SRS 6.3; M2 answer A). It is the first endpoint behind
patient_access(), so it also shows denials reaching the audit log over HTTP."""

import uuid
from datetime import date

import pytest

from app.core.scopes import ALL_SCOPES
from app.modules.profiles.models import PatientProfile
from tests.conftest import auth_header, denials

ROUTE = "/api/v1/patients/{patient_id}/profile"


@pytest.fixture
def patient(create_user, db_session):
    session = create_user(role="patient", full_name="Patient Name")
    profile = db_session.get(PatientProfile, session.user.id)
    profile.date_of_birth = date(1948, 3, 1)
    profile.gender = "male"
    db_session.flush()
    return session


def _get(client, caller, patient_id):
    headers = auth_header(caller.access_token) if caller else {}
    return client.get(ROUTE.format(patient_id=patient_id), headers=headers)


def test_patient_reads_own_basic_profile(client, patient):
    response = _get(client, patient, patient.user.id)

    assert response.status_code == 200
    body = response.json()
    assert (body["full_name"], body["gender"]) == ("Patient Name", "male")
    assert body["age"] >= 78


def test_related_doctor_without_any_scope_sees_basic_profile(
    client, patient, create_doctor, make_relationship
):
    doctor = create_doctor()
    make_relationship(patient.user.id, doctor.user.id)  # no consent scopes

    response = _get(client, doctor, patient.user.id)

    assert response.status_code == 200
    assert set(response.json()) == {"user_id", "full_name", "age", "gender"}


@pytest.mark.parametrize(
    ("caller_kind", "reason"),
    [
        ("unrelated_doctor", "no_active_relationship"),
        ("terminated_doctor", "no_active_relationship"),
        ("other_patient", "not_own_record"),
        ("physiotherapist", "physiotherapist_patient_endpoint"),
    ],
)
def test_everyone_else_is_denied_and_audited(
    client,
    patient,
    create_user,
    create_doctor,
    make_relationship,
    audit_session,
    caller_kind,
    reason,
):
    if caller_kind == "other_patient":
        caller = create_user(role="patient")
    elif caller_kind == "physiotherapist":
        caller = create_user(role="physiotherapist")
    else:
        caller = create_doctor()
        if caller_kind == "terminated_doctor":
            make_relationship(patient.user.id, caller.user.id, ALL_SCOPES, status="terminated")

    response = _get(client, caller, patient.user.id)

    assert response.status_code == 403
    [row] = denials(audit_session, caller.user.id)
    assert row.details == {
        "reason": reason,
        "operation": "read",
        "method": "GET",
        "route": ROUTE,  # the template, not the real patient id
    }
    assert row.resource_id == patient.user.id


def test_unknown_patient_id_is_403_not_404(client, create_doctor):
    assert _get(client, create_doctor(), uuid.uuid4()).status_code == 403


def test_not_logged_in_is_401(client, patient):
    assert _get(client, None, patient.user.id).status_code == 401
