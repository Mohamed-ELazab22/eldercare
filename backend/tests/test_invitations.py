"""Invitations (FR-011–FR-013, AC-02; M2 decisions 1–6)."""

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.audit import AuditLog
from app.modules.care.models import CareRelationship, ConnectionInvitation
from tests.conftest import PASSWORD, audit_events, auth_header, denials

URL = "/api/v1/invitations"
CODE_RE = re.compile(r"^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$")


def _invite(client, session, scopes=None):
    body = {} if scopes is None else {"proposed_scopes": scopes}
    response = client.post(URL, json=body, headers=auth_header(session.access_token))
    assert response.status_code == 201, response.text
    return response.json()


def _accept(client, session, code, scopes=None):
    body = {"code": code} if scopes is None else {"code": code, "scopes": scopes}
    return client.post(f"{URL}/accept", json=body, headers=auth_header(session.access_token))


def _invitation(db_session, invitation_id) -> ConnectionInvitation:
    return db_session.get(ConnectionInvitation, invitation_id)


def _expire(db_session, invitation_id):
    _invitation(db_session, invitation_id).expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db_session.flush()


# --- creating -----------------------------------------------------------------------


def test_patient_creates_invitation_with_scopes(client, create_user, db_session):
    patient = create_user(role="patient")
    before = datetime.now(UTC)

    body = _invite(client, patient, ["medications", "medical_records", "medications"])

    assert CODE_RE.match(body["code"])
    assert body["status"] == "pending"
    # Duplicates removed, fixed order.
    assert body["proposed_scopes"] == ["medical_records", "medications"]
    expires = datetime.fromisoformat(body["expires_at"])
    assert timedelta(hours=47, minutes=59) < expires - before <= timedelta(hours=48, minutes=1)
    [event] = audit_events(db_session, action="invitation.created", actor_id=patient.user.id)
    assert event.actor_id == patient.user.id
    assert event.details == {"scopes": ["medical_records", "medications"]}


def test_doctor_with_complete_profile_creates_invitation_without_scopes(client, create_doctor):
    doctor = create_doctor()
    assert _invite(client, doctor)["proposed_scopes"] is None

    response = client.post(
        URL, json={"proposed_scopes": ["documents"]}, headers=auth_header(doctor.access_token)
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "scopes_not_allowed"


def test_profile_gate_denial_is_audited(client, create_user, audit_session):
    doctor = create_user(role="doctor")  # profile not completed (FR-006)

    response = client.post(URL, json={}, headers=auth_header(doctor.access_token))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "profile_incomplete"  # unchanged code
    [row] = denials(audit_session, doctor.user.id)
    assert row.details["reason"] == "profile_incomplete"
    assert (row.resource_type, row.resource_id) == ("profile", doctor.user.id)


def test_unknown_scope_is_rejected(client, create_user):
    patient = create_user(role="patient")
    response = client.post(
        URL, json={"proposed_scopes": ["everything"]}, headers=auth_header(patient.access_token)
    )
    assert response.status_code == 422


def test_at_most_five_open_invitations(client, create_user, db_session):
    patient = create_user(role="patient")
    created = [_invite(client, patient) for _ in range(5)]

    response = client.post(URL, json={}, headers=auth_header(patient.access_token))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "too_many_invitations"

    # An expired one no longer counts, and neither does a cancelled one.
    _expire(db_session, created[0]["id"])
    _invite(client, patient)
    client.post(f"{URL}/{created[1]['id']}/cancel", headers=auth_header(patient.access_token))
    _invite(client, patient)


def test_list_shows_my_invitations_with_expired_status(client, create_user, db_session):
    patient = create_user(role="patient")
    other = create_user(role="patient")
    first = _invite(client, patient)
    _invite(client, other)
    _expire(db_session, first["id"])

    items = client.get(URL, headers=auth_header(patient.access_token)).json()["items"]

    assert [i["id"] for i in items] == [first["id"]]
    assert items[0]["status"] == "expired"


# --- cancelling ---------------------------------------------------------------------


def test_creator_cancels_once(client, create_user, db_session):
    patient = create_user(role="patient")
    invitation = _invite(client, patient)
    headers = auth_header(patient.access_token)

    response = client.post(f"{URL}/{invitation['id']}/cancel", headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    cancelled = audit_events(db_session, action="invitation.cancelled", actor_id=patient.user.id)
    assert len(cancelled) == 1

    again = client.post(f"{URL}/{invitation['id']}/cancel", headers=headers)
    assert again.status_code == 409


def test_someone_elses_invitation_cannot_be_cancelled(client, create_user):
    invitation = _invite(client, create_user(role="patient"))
    other = create_user(role="patient")

    response = client.post(
        f"{URL}/{invitation['id']}/cancel", headers=auth_header(other.access_token)
    )
    assert response.status_code == 404


# --- preview ------------------------------------------------------------------------


def test_doctor_preview_shows_only_the_patient_name(client, create_user, create_doctor):
    patient = create_user(role="patient", full_name="Patient Name")
    invitation = _invite(client, patient, ["documents"])

    response = client.post(
        f"{URL}/preview",
        json={"code": invitation["code"]},
        headers=auth_header(create_doctor().access_token),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["inviter"] == {
        "role": "patient",
        "full_name": "Patient Name",
        "specialty": None,
        "is_demo_account": None,
    }
    assert body["proposed_scopes"] == ["documents"]


def test_patient_preview_shows_doctor_identity(client, create_user, create_doctor):
    invitation = _invite(client, create_doctor(full_name="Dr. Demo", specialty="neurology"))
    patient = create_user(role="patient")

    # Typed in lower case with a space instead of the dash: still accepted.
    typed = invitation["code"].lower().replace("-", " ")
    response = client.post(
        f"{URL}/preview", json={"code": typed}, headers=auth_header(patient.access_token)
    )

    assert response.status_code == 200
    assert response.json()["inviter"] == {
        "role": "doctor",
        "full_name": "Dr. Demo",
        "specialty": "neurology",
        "is_demo_account": True,
    }


@pytest.mark.parametrize(("code", "status"), [("ABCD-EFG", 422), ("ABCD-EFG0", 422)])
def test_badly_formed_code_is_a_validation_error(client, create_user, code, status):
    patient = create_user(role="patient")
    response = client.post(
        f"{URL}/preview", json={"code": code}, headers=auth_header(patient.access_token)
    )
    assert response.status_code == status


def test_unknown_code_is_not_found(client, create_user):
    patient = create_user(role="patient")
    response = client.post(
        f"{URL}/preview", json={"code": "ABCD-EFGH"}, headers=auth_header(patient.access_token)
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "invitation_not_found"


# --- accepting ----------------------------------------------------------------------


def test_doctor_accepts_patient_code_and_gets_the_attached_scopes(
    client, create_user, create_doctor, db_session
):
    patient = create_user(role="patient", full_name="Patient Name")
    doctor = create_doctor()
    invitation = _invite(client, patient, ["medical_records", "medications"])

    response = _accept(client, doctor, invitation["code"])

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "active"
    assert body["scopes"] == ["medical_records", "medications"]
    assert body["counterpart"]["full_name"] == "Patient Name"
    stored = _invitation(db_session, invitation["id"])
    assert (stored.status, stored.accepted_by_id) == ("accepted", doctor.user.id)
    [accepted] = audit_events(db_session, action="invitation.accepted", actor_id=doctor.user.id)
    assert accepted.actor_id == doctor.user.id
    [granted] = audit_events(db_session, action="consent.granted", actor_id=patient.user.id)
    assert granted.actor_id == patient.user.id  # scopes always come from the patient
    assert granted.details == {"scopes_granted": ["medical_records", "medications"]}

    # Single use.
    assert _accept(client, create_doctor(), invitation["code"]).status_code == 404


@pytest.mark.parametrize("scopes", [None, [], ["documents"]])
def test_patient_accepts_doctor_code_choosing_scopes(client, create_user, create_doctor, scopes):
    invitation = _invite(client, create_doctor())
    patient = create_user(role="patient")

    response = _accept(client, patient, invitation["code"], scopes)

    assert response.status_code == 201, response.text
    assert response.json()["scopes"] == (scopes or [])  # none chosen: sees nothing (BR-002)
    assert response.json()["counterpart"]["is_demo_account"] is True


def test_doctor_cannot_choose_scopes_when_accepting(client, create_user, create_doctor):
    invitation = _invite(client, create_user(role="patient"))
    response = _accept(client, create_doctor(), invitation["code"], ["documents"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "scopes_not_allowed"


def test_doctor_with_incomplete_profile_cannot_accept(client, create_user, audit_session):
    invitation = _invite(client, create_user(role="patient"))
    doctor = create_user(role="doctor")

    response = _accept(client, doctor, invitation["code"])

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "profile_incomplete"
    assert denials(audit_session, doctor.user.id)[0].details["reason"] == "profile_incomplete"


@pytest.mark.parametrize("acceptor", ["same_role", "own_code"])
def test_code_for_the_wrong_role_is_denied_and_audited(
    client, create_user, audit_session, acceptor
):
    patient = create_user(role="patient")
    invitation = _invite(client, patient)
    caller = patient if acceptor == "own_code" else create_user(role="patient")

    response = _accept(client, caller, invitation["code"])

    assert response.status_code == 403
    [row] = denials(audit_session, caller.user.id)
    assert row.details["reason"] == "invitation_role_mismatch"
    assert str(row.resource_id) == invitation["id"]


def test_physiotherapist_cannot_use_invitations(client, create_user, audit_session):
    physio = create_user(role="physiotherapist")
    response = client.post(URL, json={}, headers=auth_header(physio.access_token))
    assert response.status_code == 403
    assert denials(audit_session, physio.user.id)[0].details["reason"] == "role_not_allowed"


def test_already_linked_pair_gets_409(client, create_user, create_doctor, make_relationship):
    patient = create_user(role="patient")
    doctor = create_doctor()
    make_relationship(patient.user.id, doctor.user.id)
    invitation = _invite(client, patient)

    response = _accept(client, doctor, invitation["code"])

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "already_linked"


def test_pair_can_link_again_after_the_relationship_ended(
    client, create_user, create_doctor, make_relationship, db_session
):
    patient = create_user(role="patient")
    doctor = create_doctor()
    old = make_relationship(patient.user.id, doctor.user.id, ["documents"], status="terminated")
    invitation = _invite(client, patient)

    response = _accept(client, doctor, invitation["code"])

    assert response.status_code == 201
    assert response.json()["id"] != str(old.id)
    assert response.json()["scopes"] == []  # old consents do not come back
    pairs = db_session.scalars(
        select(CareRelationship.status).where(CareRelationship.patient_id == patient.user.id)
    ).all()
    assert sorted(pairs) == ["active", "terminated"]


def test_expired_code_returns_410_and_is_audited(
    client, create_user, create_doctor, db_session, audit_session
):
    invitation = _invite(client, create_user(role="patient"))
    _expire(db_session, invitation["id"])
    doctor = create_doctor()

    response = _accept(client, doctor, invitation["code"])

    assert response.status_code == 410
    assert response.json()["error"]["code"] == "invitation_expired"
    # Written in its own transaction (the persisted status is checked with real commits
    # in test_audit_independence.py).
    events = audit_session.scalars(
        select(AuditLog).where(
            AuditLog.action == "invitation.expired",
            AuditLog.resource_id == uuid.UUID(invitation["id"]),
        )
    ).all()
    assert [(e.actor_id, str(e.resource_id)) for e in events] == [
        (doctor.user.id, invitation["id"])
    ]


def test_code_of_a_deactivated_user_is_not_found(client, create_user, create_doctor):
    patient = create_user(role="patient")
    invitation = _invite(client, patient)
    client.post(
        "/api/v1/account/deactivate",
        json={"password": PASSWORD},
        headers=auth_header(patient.access_token),
    )

    assert _accept(client, create_doctor(), invitation["code"]).status_code == 404


# --- rejecting ----------------------------------------------------------------------


def test_reject_closes_the_code(client, create_user, create_doctor, db_session):
    invitation = _invite(client, create_user(role="patient"))
    doctor = create_doctor()
    headers = auth_header(doctor.access_token)

    response = client.post(f"{URL}/reject", json={"code": invitation["code"]}, headers=headers)

    assert response.status_code == 204
    assert _invitation(db_session, invitation["id"]).status == "rejected"
    [event] = audit_events(db_session, action="invitation.rejected", actor_id=doctor.user.id)
    assert event.actor_id == doctor.user.id
    assert _accept(client, doctor, invitation["code"]).status_code == 404


# --- rate limit ---------------------------------------------------------------------


def test_code_entry_is_limited_per_user(client, create_user):
    guesser = create_user(role="patient")
    headers = auth_header(guesser.access_token)
    for _ in range(10):
        response = client.post(f"{URL}/preview", json={"code": "ABCD-EFGH"}, headers=headers)
        assert response.status_code == 404
    # Preview, accept and reject share one limit.
    response = client.post(f"{URL}/accept", json={"code": "ABCD-EFGH"}, headers=headers)
    assert response.status_code == 429

    # Another user (same IP in tests) is not affected.
    other = create_user(role="patient")
    response = client.post(
        f"{URL}/preview", json={"code": "ABCD-EFGH"}, headers=auth_header(other.access_token)
    )
    assert response.status_code == 404


def test_simultaneous_link_is_caught_by_the_database(
    client, create_user, create_doctor, make_relationship, monkeypatch
):
    """Two requests link the same pair at the same moment: both pass the "already linked"
    check, and the partial unique index stops the second one. Simulated by skipping the
    check; the request must answer 409, not 500."""
    from app.modules.care import invitations as service

    patient = create_user(role="patient")
    doctor = create_doctor()
    make_relationship(patient.user.id, doctor.user.id)
    invitation = _invite(client, patient)
    monkeypatch.setattr(service, "active_relationship", lambda *args: None)

    response = _accept(client, doctor, invitation["code"])

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "already_linked"
