"""Account deactivation, M1 part (FR-009, AC-01): revoke sessions, block login, keep data.
Ending relationships (M2) and cancelling referrals (M6) are tested in those milestones."""

from sqlalchemy import select

from app.modules.auth.models import RefreshToken, User
from app.modules.profiles.models import PatientProfile
from tests.conftest import PASSWORD, auth_header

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
