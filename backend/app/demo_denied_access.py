"""Demo of a denied request (M2 demo script, step 4), for local development only.

An unrelated doctor cannot reach another doctor's patient from the app (a doctor only
sees their own patients), so this command makes the request the app never makes:

1. log in as patient1 to learn the patient's id;
2. log in as doctor2 and call GET /patients/{patient_id}/profile;
3. print the status code and the error code (expected: 403 forbidden);
4. print the latest audit entries, like `python -m app.audit_tail`, where the
   access.denied row appears.

Run from backend/ with the virtual environment active and the server running
(python -m uvicorn app.main:app --port 8000):

    python -m app.demo_denied_access
    python -m app.demo_denied_access --doctor doctor1@eldercare.example   # 200 if linked

The password is read from SEED_DEMO_PASSWORD in .env and is never printed. The command
refuses to run when ENVIRONMENT is production or the server is not on this computer.
It exits with 0 when the request was denied with 403, and 1 otherwise.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from app import audit_tail
from app.core.config import get_settings
from app.core.database import get_session_factory

DEFAULT_BASE_URL = "http://127.0.0.1:8000/api/v1"
DEFAULT_PATIENT = "patient1@eldercare.example"
DEFAULT_DOCTOR = "doctor2@eldercare.example"
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1"})

# send(method, path, body, token) -> (status code, JSON body or {})
Send = Callable[[str, str, dict | None, str | None], tuple[int, dict]]


class DemoError(Exception):
    """A step before the profile request failed (server down, login refused)."""


@dataclass
class Outcome:
    patient_id: str
    status: int
    error_code: str | None


def refusal_reason(environment: str, base_url: str, password: str) -> str | None:
    """Why the demo must not run, or None when it may."""
    if environment == "production":
        return "ENVIRONMENT is production."
    host = urlsplit(base_url).hostname
    if host not in LOCAL_HOSTS:
        return f"the server host is {host!r}, not localhost or 127.0.0.1."
    if not password:
        return "SEED_DEMO_PASSWORD is not set in .env."
    return None


def run(send: Send, patient_email: str, doctor_email: str, password: str) -> Outcome:
    """Steps 1-3. The password is only sent to the login endpoint."""
    patient_id = _login(send, patient_email, password)["user"]["id"]
    doctor_token = _login(send, doctor_email, password)["access_token"]
    status, body = send("GET", f"/patients/{patient_id}/profile", None, doctor_token)
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    return Outcome(patient_id=patient_id, status=status, error_code=error.get("code"))


def _login(send: Send, email: str, password: str) -> dict:
    status, body = send("POST", "/auth/login", {"email": email, "password": password}, None)
    if status != 200:
        code = (body.get("error") or {}).get("code", "unknown")
        raise DemoError(f"Login as {email} failed: {status} {code}. Is the demo seeded?")
    return body


def http_sender(base_url: str) -> Send:
    """Real HTTP calls to the running server (standard library only)."""

    def send(method: str, path: str, body: dict | None, token: str | None) -> tuple[int, dict]:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(base_url + path, data=data, method=method)
        request.add_header("Content-Type", "application/json")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, _json(response.read())
        except urllib.error.HTTPError as error:  # 4xx/5xx still carry the JSON error
            return error.code, _json(error.read())
        except urllib.error.URLError as error:
            raise DemoError(
                f"Cannot reach {base_url} ({error.reason}). Start the server first: "
                "python -m uvicorn app.main:app --port 8000"
            ) from None

    return send


def _json(raw: bytes) -> dict:
    try:
        value = json.loads(raw)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Show that an unrelated doctor is denied a patient's profile (local only)."
    )
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--patient", default=DEFAULT_PATIENT)
    parser.add_argument("--doctor", default=DEFAULT_DOCTOR)
    parser.add_argument("-n", type=int, default=5, help="audit entries to print (default 5)")
    args = parser.parse_args(argv)

    settings = get_settings()
    secret = settings.seed_demo_password
    password = secret.get_secret_value() if secret else ""
    reason = refusal_reason(settings.environment, args.base_url, password)
    if reason is not None:
        sys.exit(f"Refusing to run: {reason}")

    print(f"Logging in as {args.patient} and {args.doctor} (password from .env, not shown).")
    try:
        outcome = run(http_sender(args.base_url.rstrip("/")), args.patient, args.doctor, password)
    except DemoError as error:
        sys.exit(str(error))

    print(f"GET /patients/{outcome.patient_id}/profile as {args.doctor}")
    print(f"Status: {outcome.status}   Error code: {outcome.error_code or '-'}")
    print()
    print(f"Latest {args.n} audit entries:")
    with get_session_factory()() as db:
        print("\n".join(audit_tail.latest_lines(db, args.n)) or "The audit log is empty.")
    if outcome.status != 403:
        sys.exit(f"Not denied: {args.doctor} may be linked to {args.patient}.")


if __name__ == "__main__":
    main()
