"""Password hashing and tokens (NFR-002, NFR-003; architecture section 6).

- Passwords: Argon2id. Argon2 is deliberately slow and memory-hungry, so stolen hashes
  are expensive to brute-force. We never store or log the plain password.
- Access token: a short-lived JWT (15 minutes) signed with HS256. It carries the user id
  (`sub`), the role, and the user's `token_version`. Incrementing `token_version` in the
  database invalidates every access token issued before (password change, deactivation).
- Refresh token: a long random string, not a JWT. Only its SHA-256 hash is stored, so a
  database leak does not reveal usable tokens. SHA-256 (fast) is fine here because the
  token is random with 256 bits of entropy; it cannot be guessed like a password.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import get_settings

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_TYPE = "access"

_password_hash = PasswordHash((Argon2Hasher(),))


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _password_hash.verify(password, password_hash)


@lru_cache
def _dummy_hash() -> str:
    return _password_hash.hash(secrets.token_urlsafe(16))


def verify_password_for_unknown_user(password: str) -> None:
    """Spend the same time as a real check, so response time does not reveal whether an
    email address is registered."""
    _password_hash.verify(password, _dummy_hash())


@dataclass(frozen=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    role: str
    token_version: int


class InvalidTokenError(Exception):
    """The access token is missing, malformed, expired, or wrongly signed."""


def create_access_token(user_id: uuid.UUID, role: str, token_version: int) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "role": role,
        "token_version": token_version,
        "type": ACCESS_TOKEN_TYPE,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret_key.get_secret_value(), JWT_ALGORITHM)


def decode_access_token(token: str) -> AccessTokenClaims:
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret_key.get_secret_value(),
            # Only HS256 is accepted: blocks the "alg: none" and algorithm-switching tricks.
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp", "iat"]},
        )
        if payload.get("type") != ACCESS_TOKEN_TYPE:
            raise InvalidTokenError("not an access token")
        return AccessTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            role=str(payload["role"]),
            token_version=int(payload["token_version"]),
        )
    except (jwt.PyJWTError, KeyError, ValueError, TypeError) as exc:
        raise InvalidTokenError("invalid access token") from exc


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(32)  # 32 random bytes = 256 bits


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
