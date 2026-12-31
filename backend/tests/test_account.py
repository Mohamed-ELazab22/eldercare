"""Account deactivation (FR-009): M1 part (AC-01) revokes sessions, blocks login and keeps
data; M2 part ends care relationships, revokes their consents and cancels open
invitations. Cancelling referrals (M6) is tested in that milestone."""

import pytest
from sqlalchemy import select

from app.core.access import require_access
from app.core.errors import ApiError
from app.core.scopes import ALL_SCOPES
from app.modules.auth.models import CONSENT_VERSION, RefreshToken, User
from app.modules.care.models import ConnectionInvitation, ConsentRecord
from app.modules.profiles.models import PatientProfile
from tests.conftest import PASSWORD, audit_events, auth_header

DEACTIVATE = "/api/v1/account/deactivate"


def test_deactivation_needs_the_correct_password(client, create_user, db_session):
    session = create_user()

    response = client.post(
        DEACTIVATE, json={"password": "wrong-password"}, headers=auth_header(session.access_token)
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "wrong_password"
    assert db_session.get(User, session.user.id).account_state == "active"


def test_deactivation_ends_sessions_blocks_login_and_keeps_data(client, create_user, db_session):
    session = create_user(full_name="Leaving Patient")
    other_device = client.post(
        "/api/v1/auth/login", json={"email": session.user.email, "password": PASSWORD}
    ).json()

    response = client.post(
        DEACTIVATE, json={"password": PASSWORD}, headers=auth_header(session.access_token)
    )

    assert response.status_code == 204
    # Every access token stops working immediately (token_version changed).
    for access in (session.access_token, other_device["access_token"]):
        assert client.get("/api/v1/profiles/me", headers=auth_header(access)).status_code == 401
    # Every refresh token is revoked.
    for refresh in (session.refresh_token, other_device["refresh_token"]):
        assert (
            client.post("/api/v1/auth/refresh", json={"refresh_token": refresh}).status_code == 401
        )
    # Login is refused with the same answer as a wrong password.
    login = client.post(
        "/api/v1/auth/login", json={"email": session.user.email, "password": PASSWORD}
    )
    assert login.status_code == 401
    assert login.json()["error"]["code"] == "invalid_credentials"
    # Records are kept.
    user = db_session.get(User, session.user.id)
    assert user.account_state == "deactivated"
    assert user.deactivated_at is not None
    assert db_session.get(PatientProfile, user.id).full_name == "Leaving Patient"
    active_tokens = db_session.scalars(
        select(RefreshToken).where(
            RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)
        )
    ).all()
    assert active_tokens == []


def test_email_of_deactivated_account_cannot_be_registered_again(client, create_user):
    session = create_user(email="former@example.test")
    client.post(DEACTIVATE, json={"password": PASSWORD}, headers=auth_header(session.access_token))

    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "former@example.test",
            "password": "a-good-password",
            "full_name": "Someone Else",
            "role": "patient",
            "health_data_consent": True,
            "consent_version": CONSENT_VERSION,
        },
    )

    # The account and its records still exist (not reversible, not deleted in the MVP).
    assert response.status_code == 409


def test_deactivation_does_not_affect_other_users(client, create_user):
    leaving = create_user()
    staying = create_user()

    client.post(DEACTIVATE, json={"password": PASSWORD}, headers=auth_header(leaving.access_token))

    me = client.get("/api/v1/profiles/me", headers=auth_header(staying.access_token))
    assert me.status_code == 200


# --- M2 step: care relationships and invitations ------------------------------------


def _deactivate(client, session):
    return client.post(
        "/api/v1/account/deactivate",
        json={"password": PASSWORD},
        headers=auth_header(session.access_token),
    )


def test_patient_deactivation_ends_relationships_and_cancels_open_codes(
    client, create_user, create_doctor, make_relationship, db_session
):
    patient = create_user(role="patient")
    doctors = [create_doctor(), create_doctor()]
    relationships = [make_relationship(patient.user.id, d.user.id, ALL_SCOPES) for d in doctors]
    code = client.post(
        "/api/v1/invitations", json={}, headers=auth_header(patient.access_token)
    ).json()
    other_patient_code = client.post(
        "/api/v1/invitations", json={}, headers=auth_header(create_user().access_token)
    ).json()

    assert _deactivate(client, patient).status_code == 204

    for relationship, doctor in zip(relationships, doctors, strict=True):
        db_session.refresh(relationship)
        assert relationship.status == "terminated"
        assert relationship.terminated_by_id == patient.user.id
        active = db_session.scalars(
            select(ConsentRecord).where(
                ConsentRecord.relationship_id == relationship.id,
                ConsentRecord.revoked_at.is_(None),
            )
        ).all()
        assert active == []
        [event] = audit_events(db_session, relationship.id, "relationship.terminated")
        assert event.details["via"] == "account_deactivation"
        with pytest.raises(ApiError):
            require_access(db_session, doctor.user, patient.user.id)

    assert db_session.get(ConnectionInvitation, code["id"]).status == "cancelled"
    assert db_session.get(ConnectionInvitation, other_patient_code["id"]).status == "pending"
    assert audit_events(db_session, patient.user.id, "account.deactivated") != []


def test_doctor_deactivation_empties_the_patients_care_team(
    client, create_user, create_doctor, make_relationship
):
    patient = create_user(role="patient")
    doctor = create_doctor()
    make_relationship(patient.user.id, doctor.user.id, ["documents"])

    assert _deactivate(client, doctor).status_code == 204

    response = client.get("/api/v1/relationships", headers=auth_header(patient.access_token))
    assert response.json()["items"] == []


def test_wrong_password_keeps_relationships(
    client, create_user, create_doctor, make_relationship, db_session
):
    patient = create_user(role="patient")
    relationship = make_relationship(patient.user.id, create_doctor().user.id)

    response = client.post(
        "/api/v1/account/deactivate",
        json={"password": "wrong-password"},
        headers=auth_header(patient.access_token),
    )

    assert response.status_code == 400
    db_session.refresh(relationship)
    assert relationship.status == "active"
