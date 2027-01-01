"""API tests for /auth (AC-01; development plan M1 testing list)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.modules.auth.models import CONSENT_VERSION, RefreshToken, User
from app.modules.profiles.models import PatientProfile, ProviderProfile
from tests.conftest import PASSWORD, auth_header

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"
CHANGE_PASSWORD = "/api/v1/auth/change-password"


def _register_body(**overrides) -> dict:
    body = {
        "email": "new.user@example.test",
        "password": "a-good-password",
        "full_name": "New User",
        "role": "patient",
        "health_data_consent": True,
        "consent_version": CONSENT_VERSION,
    }
    if overrides.get("role") in ("doctor", "physiotherapist"):
        body["syndicate_number"] = "12345"  # required for clinicians (ADR-042)
    body.update(overrides)
    return body


def _login(client, email: str, password: str = PASSWORD):
    return client.post(LOGIN, json={"email": email, "password": password})


# --- Registration ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("role", "profile_model"),
    [
        ("patient", PatientProfile),
        ("doctor", ProviderProfile),
        ("physiotherapist", ProviderProfile),
    ],
)
def test_register_each_role_creates_user_profile_and_tokens(
    client, db_session, role, profile_model
):
    response = client.post(REGISTER, json=_register_body(role=role))

    assert response.status_code == 201
    body = response.json()
    assert body["user"]["role"] == role
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60
    assert body["access_token"] and body["refresh_token"]
    assert "a-good-password" not in response.text

    user = db_session.scalar(select(User).where(User.email == "new.user@example.test"))
    assert user.password_hash.startswith("$argon2id$")
    profile = db_session.get(profile_model, user.id)
    assert profile.full_name == "New User"


def test_register_normalizes_email(client):
    response = client.post(REGISTER, json=_register_body(email="  Mixed.Case@Example.TEST "))

    assert response.status_code == 201
    assert response.json()["user"]["email"] == "mixed.case@example.test"


def test_register_duplicate_email_is_rejected_ignoring_case(client, create_user):
    create_user(email="taken@example.test")

    response = client.post(REGISTER, json=_register_body(email="TAKEN@example.test"))

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


@pytest.mark.parametrize("role", ["admin", "family_member", ""])
def test_register_rejects_roles_other_than_the_three(client, role):
    response = client.post(REGISTER, json=_register_body(role=role))

    assert response.status_code == 422


def test_register_rejects_unknown_fields(client):
    response = client.post(REGISTER, json=_register_body(is_admin=True))

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("password", "status"),
    # Varied characters, so only the length decides (a repeat is refused as easy to guess).
    [
        ("k9-tx7q", 422),
        ("k9-tx7qa", 201),
        ("k9-t" + "x7qa" * 31, 201),
        ("k9-t" + "x7qa" * 31 + "z", 422),
    ],
)
def test_register_password_length_limits(client, password, status):
    response = client.post(REGISTER, json=_register_body(password=password))

    assert response.status_code == status


@pytest.mark.parametrize("email", ["not-an-email", "a@b", "two@@example.test", "sp ace@x.test"])
def test_register_rejects_invalid_email(client, email):
    response = client.post(REGISTER, json=_register_body(email=email))

    assert response.status_code == 422


@pytest.mark.parametrize("full_name", ["", " ", "A", "x" * 121])
def test_register_rejects_invalid_full_name(client, full_name):
    response = client.post(REGISTER, json=_register_body(full_name=full_name))

    assert response.status_code == 422


# --- Login ----------------------------------------------------------------------------


def test_login_returns_tokens(client, create_user):
    create_user(role="doctor", email="doc@example.test")

    response = _login(client, "DOC@example.test")

    assert response.status_code == 200
    assert response.json()["user"]["role"] == "doctor"


def test_wrong_password_and_unknown_email_get_the_same_answer(client, create_user):
    create_user(email="known@example.test")

    wrong_password = _login(client, "known@example.test", "wrong-password")
    unknown_email = _login(client, "nobody@example.test")

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()
    assert wrong_password.json()["error"]["code"] == "invalid_credentials"


# --- Protected endpoints and access tokens --------------------------------------------


def test_protected_endpoint_requires_a_token(client):
    response = client.post(
        CHANGE_PASSWORD, json={"current_password": PASSWORD, "new_password": "another-pass"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


def test_garbage_token_is_rejected(client):
    response = client.post(
        CHANGE_PASSWORD,
        json={"current_password": PASSWORD, "new_password": "another-pass"},
        headers=auth_header("not-a-token"),
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


# --- Refresh rotation and reuse -------------------------------------------------------


def test_refresh_rotates_the_token(client, create_user, db_session):
    session = create_user()

    response = client.post(REFRESH, json={"refresh_token": session.refresh_token})

    assert response.status_code == 200
    new = response.json()
    assert new["refresh_token"] != session.refresh_token
    old_row, new_row = (
        db_session.scalar(
            select(RefreshToken).where(
                RefreshToken.user_id == session.user.id, RefreshToken.revoked_at.is_not(None)
            )
        ),
        db_session.scalar(
            select(RefreshToken).where(
                RefreshToken.user_id == session.user.id, RefreshToken.revoked_at.is_(None)
            )
        ),
    )
    assert old_row.replaced_by_id == new_row.id
    # The new refresh token works in turn.
    assert client.post(REFRESH, json={"refresh_token": new["refresh_token"]}).status_code == 200


def test_reused_refresh_token_revokes_all_sessions_of_the_user(client, create_user):
    session = create_user()
    other_device = _login(client, session.user.email).json()
    rotated = client.post(REFRESH, json={"refresh_token": session.refresh_token}).json()

    # Someone replays the old (already exchanged) token.
    reuse = client.post(REFRESH, json={"refresh_token": session.refresh_token})

    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "refresh_token_reused"
    # Both the rotated token and the other device's token are now revoked.
    for token in (rotated["refresh_token"], other_device["refresh_token"]):
        assert client.post(REFRESH, json={"refresh_token": token}).status_code == 401


def test_unknown_refresh_token_is_rejected(client):
    response = client.post(REFRESH, json={"refresh_token": "never-issued"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_refresh_token"


def test_expired_refresh_token_is_rejected(client, create_user, db_session):
    session = create_user()
    row = db_session.scalar(select(RefreshToken).where(RefreshToken.user_id == session.user.id))
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.commit()

    response = client.post(REFRESH, json={"refresh_token": session.refresh_token})

    assert response.status_code == 401


# --- Logout ---------------------------------------------------------------------------


def test_logout_revokes_only_this_session(client, create_user):
    session = create_user()
    other_device = _login(client, session.user.email).json()

    response = client.post(LOGOUT, json={"refresh_token": session.refresh_token})

    assert response.status_code == 204
    revoked = client.post(REFRESH, json={"refresh_token": session.refresh_token})
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] == "invalid_refresh_token"  # not treated as theft
    assert (
        client.post(REFRESH, json={"refresh_token": other_device["refresh_token"]}).status_code
        == 200
    )


def test_logout_is_idempotent(client, create_user):
    session = create_user()

    first = client.post(LOGOUT, json={"refresh_token": session.refresh_token})
    second = client.post(LOGOUT, json={"refresh_token": session.refresh_token})
    unknown = client.post(LOGOUT, json={"refresh_token": "never-issued"})

    assert first.status_code == second.status_code == unknown.status_code == 204


@pytest.mark.parametrize(
    "password",
    [
        "12345678",
        "11111111",
        "password",
        "Password",
        "qwerty123",
        "87654321",
        "abcdefgh",
        "qwertyui",
        "abababab",
        "123123123",
        " 12345678 ",
    ],
)
def test_register_refuses_a_password_that_is_easy_to_guess(client, db_session, password):
    response = client.post(REGISTER, json=_register_body(password=password))

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "weak_password"
    # Nothing is created.
    assert db_session.scalar(select(User).where(User.email == "new.user@example.test")) is None


# --- Password change ------------------------------------------------------------------


def test_change_password_needs_the_current_password(client, create_user):
    session = create_user()

    response = client.post(
        CHANGE_PASSWORD,
        json={"current_password": "wrong-password", "new_password": "a-new-password"},
        headers=auth_header(session.access_token),
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "wrong_password"


def test_change_password_ends_other_sessions_and_keeps_this_one(client, create_user):
    session = create_user()
    other_device = _login(client, session.user.email).json()

    response = client.post(
        CHANGE_PASSWORD,
        json={"current_password": PASSWORD, "new_password": "a-new-password"},
        headers=auth_header(session.access_token),
    )

    assert response.status_code == 200
    new = response.json()
    # Old access tokens (this device and the other) no longer work: token_version changed.
    for old_access in (session.access_token, other_device["access_token"]):
        check = client.post(
            CHANGE_PASSWORD,
            json={"current_password": "a-new-password", "new_password": "a-new-password"},
            headers=auth_header(old_access),
        )
        assert check.status_code == 401
    # Old refresh tokens are revoked.
    for old_refresh in (session.refresh_token, other_device["refresh_token"]):
        assert client.post(REFRESH, json={"refresh_token": old_refresh}).status_code == 401
    # The returned tokens continue this session.
    assert client.post(REFRESH, json={"refresh_token": new["refresh_token"]}).status_code == 200
    # Only the new password logs in.
    assert _login(client, session.user.email).status_code == 401
    assert _login(client, session.user.email, "a-new-password").status_code == 200


def test_change_password_enforces_length_rules(client, create_user):
    session = create_user()

    response = client.post(
        CHANGE_PASSWORD,
        json={"current_password": PASSWORD, "new_password": "short"},
        headers=auth_header(session.access_token),
    )

    assert response.status_code == 422


@pytest.mark.parametrize("new_password", ["12345678", "password", "99999999", "asdfghjkl"])
def test_change_password_refuses_a_password_that_is_easy_to_guess(
    client, create_user, new_password
):
    session = create_user()

    response = client.post(
        CHANGE_PASSWORD,
        json={"current_password": PASSWORD, "new_password": new_password},
        headers=auth_header(session.access_token),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "weak_password"
    # The old password still works and the session was not ended.
    assert _login(client, session.user.email).status_code == 200


# --- Rate limits (M1 decision 4) ------------------------------------------------------


def test_login_is_limited_to_5_per_minute_per_ip(client, create_user):
    create_user(email="limited@example.test")

    statuses = [
        _login(client, "limited@example.test", "wrong-password").status_code for _ in range(5)
    ]
    sixth = _login(client, "limited@example.test")  # correct password, still blocked

    assert statuses == [401] * 5
    assert sixth.status_code == 429
    assert sixth.json()["error"]["code"] == "rate_limited"


def test_change_password_is_limited_to_5_per_minute_per_user(client, create_user):
    # It checks the current password, so it is limited like login (review finding).
    session = create_user(email="changer@example.test")
    other = create_user(email="other@example.test")

    def change(who, current):
        return client.post(
            CHANGE_PASSWORD,
            json={"current_password": current, "new_password": "a-new-password"},
            headers=auth_header(who.access_token),
        )

    statuses = [change(session, "wrong-password").status_code for _ in range(5)]
    sixth = change(session, PASSWORD)  # correct password, still blocked

    assert statuses == [400] * 5
    assert sixth.status_code == 429
    assert sixth.json()["error"]["code"] == "rate_limited"
    # Another user from the same address has a counter of their own.
    assert change(other, PASSWORD).status_code == 200


def test_registration_is_limited_to_3_per_minute_per_ip(client):
    statuses = [
        client.post(REGISTER, json=_register_body(email=f"r{i}@example.test")).status_code
        for i in range(4)
    ]

    assert statuses == [201, 201, 201, 429]
