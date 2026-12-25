"""Rate limiting (NFR-005): per IP address on login and registration (M1 decision 4),
per user on invitation-code entry (M2 decision 5) and on password change.

slowapi counts requests per client IP in memory. That is enough for one backend process;
if the demo ever runs several processes or sits behind a proxy (M9), the storage and the
way the client IP is read must be revisited.
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.core.errors import error_response
from app.core.security import InvalidTokenError, decode_access_token

LOGIN_LIMIT = "5/minute"
REGISTER_LIMIT = "3/minute"

limiter = Limiter(key_func=get_remote_address, storage_uri="memory://")


async def _rate_limit_handler(_: Request, __: RateLimitExceeded) -> JSONResponse:
    return error_response(429, "rate_limited", "Too many attempts. Please wait a minute.")


def register_rate_limiting(app: FastAPI) -> None:
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_handler)


# Entering an invitation code (preview, accept, reject): 10 attempts per minute per user,
# shared by the three endpoints, so codes cannot be guessed (M2 decision 5).
CODE_ENTRY_LIMIT = "10/minute"


def user_or_ip(request: Request) -> str:
    """Rate-limit key: the logged-in user's id, or the IP address without a valid token.
    Only reads the token; the endpoint itself still does the full identity check."""
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        try:
            return f"user:{decode_access_token(header[7:]).user_id}"
        except InvalidTokenError:
            pass
    return get_remote_address(request)


code_entry_limit = limiter.shared_limit(
    CODE_ENTRY_LIMIT, scope="invitation_code", key_func=user_or_ip
)


# Asking the LLM for name suggestions (FR-045): 20 per minute per doctor, so a client
# cannot run up provider costs (architecture section 6).
SUGGEST_LIMIT = "20/minute"
suggest_limit = limiter.limit(SUGGEST_LIMIT, key_func=user_or_ip)


# Changing the password checks the current one, so it is limited like login: 5 attempts
# per minute, counted per user (falling back to the IP address), so a stolen session
# cannot be used to guess the current password, and patients on the same network do not
# share one counter.
CHANGE_PASSWORD_LIMIT = LOGIN_LIMIT
change_password_limit = limiter.limit(CHANGE_PASSWORD_LIMIT, key_func=user_or_ip)
