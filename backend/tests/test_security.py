"""Unit tests for password hashing and tokens (core/security.py)."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from tests.conftest import APP_PASSWORD_HASH


def test_password_hash_is_argon2id_and_verifies():
    hashed = hash_password("correct horse")

    assert hashed.startswith("$argon2id$")
    assert "correct horse" not in hashed
    assert verify_password("correct horse", hashed)
    assert not verify_password("wrong horse", hashed)


def test_application_uses_full_strength_argon2():
    # Tests swap in a cheap hasher (conftest.py); the application's own must stay strong.
    hashed = APP_PASSWORD_HASH.hash("correct horse")

    assert hashed.startswith("$argon2id$v=19$m=65536,t=3,p=4$")


def test_same_password_gives_different_hashes():
    # A random salt per hash: equal passwords cannot be spotted in the database.
    assert hash_password("same password") != hash_password("same password")


def test_access_token_round_trip():
    user_id = uuid.uuid4()
    token = create_access_token(user_id, "doctor", 3)

    claims = decode_access_token(token)

    assert claims.user_id == user_id
    assert claims.role == "doctor"
    assert claims.token_version == 3


def test_access_token_expires_after_15_minutes():
    token = create_access_token(uuid.uuid4(), "patient", 1)
    payload = jwt.decode(token, options={"verify_signature": False})

    assert payload["exp"] - payload["iat"] == 15 * 60


def _encode(payload: dict, key: str | None = None, algorithm: str = "HS256") -> str:
    key = key or get_settings().jwt_secret_key.get_secret_value()
    return jwt.encode(payload, key, algorithm)


def _valid_payload(**overrides) -> dict:
    now = datetime.now(UTC)
    payload = {
        "sub": str(uuid.uuid4()),
        "role": "patient",
        "token_version": 1,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=15),
    }
    payload.update(overrides)
    return payload


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(
            _encode(_valid_payload(exp=datetime.now(UTC) - timedelta(seconds=1))), id="expired"
        ),
        pytest.param(
            _encode(_valid_payload(), key="another-key-that-is-long-enough-0123456789"),
            id="wrong-key",
        ),
        pytest.param(_encode(_valid_payload(type="refresh")), id="wrong-type"),
        pytest.param(_encode(_valid_payload(sub="not-a-uuid")), id="bad-subject"),
        pytest.param(
            jwt.encode(_valid_payload(), key=None, algorithm="none"), id="alg-none-unsigned"
        ),
        pytest.param("not.a.jwt", id="garbage"),
    ],
)
def test_invalid_access_tokens_are_rejected(token):
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)


def test_refresh_tokens_are_random_and_hashed():
    first, second = generate_refresh_token(), generate_refresh_token()

    assert first != second
    assert len(first) >= 43  # 32 random bytes, base64url
    assert hash_refresh_token(first) == hash_refresh_token(first)
    assert len(hash_refresh_token(first)) == 64
    assert first not in hash_refresh_token(first)
