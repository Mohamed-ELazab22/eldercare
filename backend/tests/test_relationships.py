"""Care relationships and consent changes (FR-013–FR-016, AC-02)."""

import uuid
from datetime import date

import pytest
from sqlalchemy import func, select

from app.core.access import require_access
from app.core.errors import ApiError
from app.core.scopes import Scope
from app.modules.care.models import ConsentRecord
from app.modules.care.schemas import age_on
from app.modules.profiles.models import PatientProfile
from tests.conftest import audit_events, auth_header, denials

URL = "/api/v1/relationships"


@pytest.fixture
def linked(create_user, create_doctor, make_relationship, db_session):
    """patient + doctor with medical_records and documents granted."""
    patient = create_user(role="patient", full_name="Patient Name")
    profile = db_session.get(PatientProfile, patient.user.id)
    profile.date_of_birth = date(1950, 1, 1)
    profile.gender = "female"
    doctor = create_doctor(full_name="Dr. Demo", specialty="geriatrics")
    relationship = make_relationship(
        patient.user.id, doctor.user.id, [Scope.MEDICAL_RECORDS, Scope.DOCUMENTS]
    )
    return patient, doctor, relationship


def _set(client, session, relationship_id, scopes):
    return client.put(
        f"{URL}/{relationship_id}/consents",
        json={"scopes": scopes},
        headers=auth_header(session.access_token),
    )


def _terminate(client, session, relationship_id):
    return client.post(
        f"{URL}/{relationship_id}/terminate", headers=auth_header(session.access_token)
    )


def _allowed(db_session, user, patient_id, scope) -> bool:
    try:
        require_access(db_session, user, patient_id, scope)
        return True
    except ApiError:
        return False


# --- listing ------------------------------------------------------------------------


def test_patient_sees_care_team(client, linked):
    patient, doctor, relationship = linked

    items = client.get(URL, headers=auth_header(patient.access_token)).json()["items"]

    assert len(items) == 1
    assert items[0]["id"] == str(relationship.id)
    assert items[0]["scopes"] == ["medical_records", "documents"]
    assert items[0]["counterpart"] == {
        "user_id": str(doctor.user.id),
        "role": "doctor",
        "full_name": "Dr. Demo",
        "specialty": "geriatrics",
        "is_demo_account": True,
        "age": None,
        "gender": None,
    }


def test_doctor_sees_basic_profile_of_related_patient(client, linked):
    patient, doctor, _ = linked

    [item] = client.get(URL, headers=auth_header(doctor.access_token)).json()["items"]

    counterpart = item["counterpart"]
    assert counterpart["full_name"] == "Patient Name"
    assert counterpart["gender"] == "female"
    assert counterpart["age"] >= 76  # born 1950-01-01
    assert counterpart["specialty"] is None


def test_ended_relationships_are_listed_only_on_request(client, linked):
    patient, _, relationship = linked
    _terminate(client, patient, relationship.id)
    headers = auth_header(patient.access_token)

    assert client.get(URL, headers=headers).json()["items"] == []
    [ended] = client.get(URL, params={"include_ended": True}, headers=headers).json()["items"]
    assert ended["status"] == "terminated"
    assert ended["scopes"] == []


def test_physiotherapist_has_no_relationships(client, create_user, audit_session):
    physio = create_user(role="physiotherapist")
    assert client.get(URL, headers=auth_header(physio.access_token)).status_code == 403
    assert len(denials(audit_session, physio.user.id)) == 1


# --- changing scopes ----------------------------------------------------------------


def test_patient_changes_scopes_and_it_applies_on_the_next_request(client, linked, db_session):
    patient, doctor, relationship = linked
    assert _allowed(db_session, doctor.user, patient.user.id, Scope.MEDICAL_RECORDS)

    response = _set(client, patient, relationship.id, ["documents", "medications"])

    assert response.status_code == 200, response.text
    assert response.json()["scopes"] == ["medications", "documents"]
    assert not _allowed(db_session, doctor.user, patient.user.id, Scope.MEDICAL_RECORDS)
    assert _allowed(db_session, doctor.user, patient.user.id, Scope.MEDICATIONS)

    [revoked] = audit_events(db_session, relationship.id, "consent.revoked")
    assert revoked.details == {"scopes_revoked": ["medical_records"]}
    granted = audit_events(db_session, relationship.id, "consent.granted")
    assert granted[-1].details == {"scopes_granted": ["medications"]}


def test_granting_again_adds_a_new_row_and_keeps_history(client, linked, db_session):
    patient, _, relationship = linked
    _set(client, patient, relationship.id, [])
    _set(client, patient, relationship.id, ["documents"])

    rows = db_session.scalar(
        select(func.count())
        .select_from(ConsentRecord)
        .where(ConsentRecord.relationship_id == relationship.id)
    )
    assert rows == 3  # medical_records + documents (revoked), documents (active)


def test_same_scopes_change_nothing(client, linked, db_session):
    patient, _, relationship = linked
    response = _set(client, patient, relationship.id, ["documents", "medical_records"])

    assert response.status_code == 200
    assert audit_events(db_session, relationship.id, "consent.revoked") == []


def test_empty_scope_list_removes_everything(client, linked, db_session):
    patient, doctor, relationship = linked

    assert _set(client, patient, relationship.id, []).json()["scopes"] == []
    for scope in Scope:
        assert not _allowed(db_session, doctor.user, patient.user.id, scope)
    # The relationship itself stays; the basic profile still needs only the relationship.
    assert _allowed(db_session, doctor.user, patient.user.id, None)


def test_doctor_cannot_change_scopes(client, linked, audit_session):
    _, doctor, relationship = linked

    response = _set(client, doctor, relationship.id, ["medications"])

    assert response.status_code == 403
    assert denials(audit_session, doctor.user.id)[0].details["reason"] == "role_not_allowed"


@pytest.mark.parametrize("target", ["someone_elses", "unknown"])
def test_patient_cannot_touch_other_relationships(
    client, linked, create_user, audit_session, target
):
    _, _, relationship = linked
    other = create_user(role="patient")
    relationship_id = relationship.id if target == "someone_elses" else uuid.uuid4()

    response = _set(client, other, relationship_id, ["medications"])

    assert response.status_code == 403
    [row] = denials(audit_session, other.user.id)
    assert row.details["reason"] == "not_participant"
    assert row.resource_id == relationship_id


def test_scopes_of_an_ended_relationship_cannot_change(client, linked):
    patient, _, relationship = linked
    _terminate(client, patient, relationship.id)

    response = _set(client, patient, relationship.id, ["documents"])

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "relationship_ended"


# --- ending -------------------------------------------------------------------------


@pytest.mark.parametrize("ended_by", ["patient", "doctor"])
def test_either_side_ends_and_the_doctor_loses_access(client, linked, db_session, ended_by):
    patient, doctor, relationship = linked
    actor = patient if ended_by == "patient" else doctor

    response = _terminate(client, actor, relationship.id)

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["scopes"]) == ("terminated", [])
    assert body["terminated_at"] is not None
    assert relationship.terminated_by_id == actor.user.id
    active = db_session.scalar(
        select(func.count())
        .select_from(ConsentRecord)
        .where(ConsentRecord.relationship_id == relationship.id, ConsentRecord.revoked_at.is_(None))
    )
    assert active == 0
    [event] = audit_events(db_session, relationship.id, "relationship.terminated")
    assert event.actor_id == actor.user.id
    assert event.details == {"scopes_revoked": ["medical_records", "documents"]}
    # Next request: no access at all, not even the basic profile.
    assert not _allowed(db_session, doctor.user, patient.user.id, None)
    assert not _allowed(db_session, doctor.user, patient.user.id, Scope.DOCUMENTS)
    # Ending twice is a conflict, not a second termination.
    assert _terminate(client, actor, relationship.id).status_code == 409


def test_outsider_cannot_end_a_relationship(client, linked, create_doctor, audit_session):
    _, _, relationship = linked
    outsider = create_doctor()

    assert _terminate(client, outsider, relationship.id).status_code == 403
    assert denials(audit_session, outsider.user.id)[0].details["reason"] == "not_participant"


# --- helpers ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("born", "today", "age"),
    [
        (date(1950, 6, 15), date(2026, 6, 14), 75),
        (date(1950, 6, 15), date(2026, 6, 15), 76),
        (None, date(2026, 1, 1), None),
    ],
)
def test_age_counts_full_years(born, today, age):
    assert age_on(born, today) == age
