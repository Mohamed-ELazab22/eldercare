"""Central access policy (ADR-011, NFR-004). Every protected endpoint depends on it.

The policy checks, in order: identity, role, relationship or accepted referral, consent
scope, ownership, operation. M1 implements the first two:

- identity: a valid access token for an existing, active user whose token_version still
  matches (so password change and deactivation end sessions on the next request);
- role: the endpoint is allowed for the user's role.

M1 endpoints only act on the caller's own account ("/me"), so ownership is implied.
M2 adds relationships and consent scopes here, and writes denials to the audit log.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.core.roles import Role
from app.core.security import InvalidTokenError, decode_access_token
from app.modules.auth.models import User

# auto_error=False: we return our own standard error instead of FastAPI's default.
# In /docs this shows an "Authorize" button where you paste an access token.
_bearer = HTTPBearer(auto_error=False, description="Paste the access_token from /auth/login.")


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    if credentials is None:
        raise ApiError(401, "not_authenticated", "Log in to continue.")
    try:
        claims = decode_access_token(credentials.credentials)
    except InvalidTokenError as exc:
        raise ApiError(401, "invalid_token", "The session is invalid or has expired.") from exc

    user = db.get(User, claims.user_id)
    # One message for all cases, so a token cannot be used to probe account state.
    if user is None or not user.is_active or user.token_version != claims.token_version:
        raise ApiError(401, "invalid_token", "The session is invalid or has expired.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: Role) -> Callable[[User], User]:
    """Dependency factory: allow only the given roles (the role comes from the database,
    not from the token)."""
    allowed = frozenset(roles)

    def dependency(user: CurrentUser) -> User:
        if user.role not in allowed:
            raise ApiError(403, "forbidden", "Your role is not allowed to do this.")
        return user

    return dependency
