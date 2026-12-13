"""Rate limiting per IP address on login and registration (NFR-005; M1 decision 4).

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

LOGIN_LIMIT = "5/minute"
REGISTER_LIMIT = "3/minute"

limiter = Limiter(key_func=get_remote_address, storage_uri="memory://")


async def _rate_limit_handler(_: Request, __: RateLimitExceeded) -> JSONResponse:
    return error_response(429, "rate_limited", "Too many attempts. Please wait a minute.")


def register_rate_limiting(app: FastAPI) -> None:
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_handler)
