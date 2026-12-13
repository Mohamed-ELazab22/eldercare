"""Development-only reset of demo activity (M2 decision 9 and answer B).

Deletes ALL invitations, care relationships, consents and audit log entries, so the
demo can start again from the seeded users. Users and profiles are kept.

Run from backend/ with the virtual environment active:

    python -m app.dev_reset --confirm-delete-demo-activity

It refuses to run unless all three hold:
- ENVIRONMENT is not "production";
- the database host is localhost or 127.0.0.1 (a forgotten ENVIRONMENT on a server
  defaults to "development", so the host is checked too);
- the confirmation flag is given.

The audit log is append-only: a trigger blocks UPDATE and DELETE. TRUNCATE is a different
statement that the row trigger does not see; this command is the only place that uses it.
"""

import argparse
import sys
from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_session_factory

CONFIRM_FLAG = "--confirm-delete-demo-activity"
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1"})
TABLES = ("consent_records", "care_relationships", "connection_invitations", "audit_logs")


def refusal_reason(environment: str, database_url: str, confirmed: bool) -> str | None:
    """Why the reset must not run, or None when it may."""
    if environment == "production":
        return "ENVIRONMENT is production."
    host = make_url(database_url).host
    if host not in LOCAL_HOSTS:
        return f"the database host is {host!r}, not localhost or 127.0.0.1."
    if not confirmed:
        return f"add {CONFIRM_FLAG} to confirm that all demo activity will be deleted."
    return None


def reset(db: Session) -> None:
    """TRUNCATE the M2 activity tables. The caller commits."""
    db.execute(text(f"TRUNCATE {', '.join(TABLES)}"))


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Delete all invitations, relationships, consents and audit entries "
        "(local development only)."
    )
    parser.add_argument(CONFIRM_FLAG, dest="confirmed", action="store_true")
    args = parser.parse_args(argv)

    settings = get_settings()
    reason = refusal_reason(settings.environment, settings.database_url, args.confirmed)
    if reason is not None:
        sys.exit(f"Refusing to reset: {reason}")
    with get_session_factory()() as db:
        reset(db)
        db.commit()
    print("Deleted all invitations, care relationships, consents and audit log entries.")
    print("Users and profiles are unchanged.")


if __name__ == "__main__":
    main()
