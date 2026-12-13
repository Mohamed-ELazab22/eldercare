"""Authentication rules (FR-001–FR-004, NFR-002, NFR-003). Routers stay thin; the logic
lives here so it can be read and tested in one place."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.roles import Role
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
    verify_password_for_unknown_user,
)
from app.modules.auth.models import RefreshToken, User
from app.modules.auth.schemas import AuthResponse, RegisterRequest, UserOut
from app.modules.profiles.models import PatientProfile, ProviderProfile

_INVALID_CREDENTIALS = ApiError(401, "invalid_credentials", "Email or password is incorrect.")
_INVALID_REFRESH = ApiError(401, "invalid_refresh_token", "Please log in again.")


def _now() -> datetime:
    return datetime.now(UTC)


def _issue_tokens(db: Session, user: User) -> tuple[AuthResponse, RefreshToken]:
    """Create a new session: a refresh token row plus a fresh access token.
    Returns the response and the new row. The caller commits."""
    settings = get_settings()
    raw_refresh = generate_refresh_token()
    row = RefreshToken(
        id=uuid.uuid4(),
        user_id=user.id,
        token_hash=hash_refresh_token(raw_refresh),
        expires_at=_now() + timedelta(days=settings.refresh_token_days),
    )
    db.add(row)
    response = AuthResponse(
        access_token=create_access_token(user.id, user.role, user.token_version),
        refresh_token=raw_refresh,
        expires_in=settings.access_token_minutes * 60,
        user=UserOut(id=user.id, email=user.email, role=user.role),
    )
    return response, row


def revoke_all_refresh_tokens(db: Session, user_id: uuid.UUID) -> None:
    """Revoke every refresh token of the user that is still active. The caller commits."""
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


def register(db: Session, data: RegisterRequest) -> AuthResponse:
    if db.scalar(select(User.id).where(User.email == data.email)) is not None:
        raise ApiError(409, "email_taken", "An account with this email already exists.")

    user = User(
        id=uuid.uuid4(),
        email=data.email,
        password_hash=hash_password(data.password),
        role=data.role,
    )
    db.add(user)
    db.flush()  # the profile row references the user, so the user row goes first
    # Every account gets its profile row now, so later code never has to handle "no profile".
    if data.role == Role.PATIENT:
        db.add(PatientProfile(user_id=user.id, full_name=data.full_name))
    else:
        db.add(ProviderProfile(user_id=user.id, full_name=data.full_name))

    response, _ = _issue_tokens(db, user)
    try:
        db.commit()
    except IntegrityError as exc:
        # Two registrations with the same email at the same moment: the unique constraint
        # stops the second one.
        db.rollback()
        raise ApiError(409, "email_taken", "An account with this email already exists.") from exc
    return response


def login(db: Session, email: str, password: str) -> AuthResponse:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        verify_password_for_unknown_user(password)
        raise _INVALID_CREDENTIALS
    if not verify_password(password, user.password_hash):
        raise _INVALID_CREDENTIALS
    # Deactivated accounts get the same answer as a wrong password (FR-009: login blocked).
    if not user.is_active:
        raise _INVALID_CREDENTIALS

    response, _ = _issue_tokens(db, user)
    db.commit()
    return response


def refresh(db: Session, raw_token: str) -> AuthResponse:
    """Rotation: each refresh token works once and is replaced by a new one."""
    # FOR UPDATE locks the row, so two simultaneous refreshes with the same token cannot
    # both succeed; the second waits and then sees the token as already used.
    token = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(raw_token))
        .with_for_update()
    )
    if token is None:
        raise _INVALID_REFRESH

    if token.revoked_at is not None:
        if token.replaced_by_id is not None:
            # This token was already exchanged. Someone is using an old copy, which means it
            # may have been stolen: end all of the user's sessions (M1 decision 4).
            revoke_all_refresh_tokens(db, token.user_id)
            db.commit()
            raise ApiError(401, "refresh_token_reused", "Please log in again.")
        raise _INVALID_REFRESH  # logged out or revoked

    if token.expires_at <= _now():
        raise _INVALID_REFRESH

    user = db.get(User, token.user_id)
    if user is None or not user.is_active:
        raise _INVALID_REFRESH

    response, new_token = _issue_tokens(db, user)
    db.flush()  # insert the new row first: replaced_by_id is a foreign key to it
    token.revoked_at = _now()
    token.replaced_by_id = new_token.id
    db.commit()
    return response


def logout(db: Session, raw_token: str) -> None:
    """Revoke this session's refresh token (FR-002). Unknown or already revoked tokens are
    ignored, so logging out twice is harmless and reveals nothing."""
    token = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_token))
    )
    if token is not None and token.revoked_at is None:
        token.revoked_at = _now()
        db.commit()


def change_password(
    db: Session, user: User, current_password: str, new_password: str
) -> AuthResponse:
    """FR-003: needs the current password; ends all other sessions.

    Incrementing token_version invalidates every access token, and all refresh tokens are
    revoked. The caller's own session continues with the new tokens returned here."""
    if not verify_password(current_password, user.password_hash):
        raise ApiError(400, "wrong_password", "The current password is incorrect.")

    user.password_hash = hash_password(new_password)
    user.token_version += 1
    revoke_all_refresh_tokens(db, user.id)
    response, _ = _issue_tokens(db, user)
    db.commit()
    return response
