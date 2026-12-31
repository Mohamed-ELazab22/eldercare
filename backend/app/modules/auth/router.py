"""/auth endpoints. slowapi needs the `request` parameter to find the client IP."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.access import CurrentUser
from app.core.database import get_db
from app.core.rate_limit import LOGIN_LIMIT, REGISTER_LIMIT, change_password_limit, limiter
from app.modules.auth import service
from app.modules.auth.schemas import (
    AuthResponse,
    ChangePasswordRequest,
    ConsentRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])

Db = Annotated[Session, Depends(get_db)]


@router.post("/register", status_code=201)
@limiter.limit(REGISTER_LIMIT)
def register(request: Request, body: RegisterRequest, db: Db) -> AuthResponse:
    """Create an account (patient, doctor, or physiotherapist) and log in."""
    return service.register(db, body)


@router.post("/login")
@limiter.limit(LOGIN_LIMIT)
def login(request: Request, body: LoginRequest, db: Db) -> AuthResponse:
    return service.login(db, body.email, body.password)


@router.post("/refresh")
def refresh(body: RefreshRequest, db: Db) -> AuthResponse:
    """Exchange a refresh token for a new token pair. The old refresh token stops working."""
    return service.refresh(db, body.refresh_token)


@router.post("/logout", status_code=204)
def logout(body: RefreshRequest, db: Db) -> Response:
    """End this session by revoking its refresh token."""
    service.logout(db, body.refresh_token)
    return Response(status_code=204)


@router.post("/change-password")
@change_password_limit
def change_password(
    request: Request, body: ChangePasswordRequest, user: CurrentUser, db: Db
) -> AuthResponse:
    """Change the password. All other sessions end; use the returned tokens from now on."""
    return service.change_password(db, user, body.current_password, body.new_password)


@router.post("/consent")
def accept_consent(body: ConsentRequest, user: CurrentUser, db: Db) -> UserOut:
    """Agree to the current health-data consent text (accounts made before it, M16)."""
    return service.accept_consent(db, user)
