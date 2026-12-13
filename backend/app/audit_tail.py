"""Print the latest audit log entries (M2 decision 8). There is no admin screen; this is
how the team shows the audit log in the demo.

Run from backend/ with the virtual environment active:

    python -m app.audit_tail          # latest 20 entries
    python -m app.audit_tail -n 50    # latest 50

Prints time (UTC), outcome, action, the actor's role and (synthetic demo) email, the
resource, and the metadata. The audit log never contains medical content, IP addresses
or text a user typed, so neither does this output. Read-only.
"""

import argparse
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.core.database import get_session_factory
from app.modules.auth.models import User


def latest_lines(db: Session, limit: int) -> list[str]:
    """The newest `limit` entries, printed oldest first (like `tail`)."""
    rows = db.execute(
        select(AuditLog, User.role, User.email)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id)
        .limit(limit)
    ).all()
    return [_line(*row) for row in reversed(rows)]


def _line(entry: AuditLog, role: str | None, email: str | None) -> str:
    if entry.actor_id is None:
        actor = "-"
    elif email is None:
        actor = f"unknown user {entry.actor_id}"  # e.g. a deleted test user
    else:
        actor = f"{role} {email}"
    resource = entry.resource_type
    if entry.resource_id is not None:
        resource += f" {entry.resource_id}"
    details = " ".join(f"{key}={_text(value)}" for key, value in sorted(entry.details.items()))
    time = entry.created_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    return f"{time}  {entry.outcome:7}  {entry.action:24}  {actor}  [{resource}]  {details}"


def _text(value: object) -> str:
    return ",".join(value) if isinstance(value, list) else str(value)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Print the latest audit log entries.")
    parser.add_argument("-n", type=int, default=20, help="how many entries (default 20)")
    args = parser.parse_args(argv)
    if not 1 <= args.n <= 1000:
        parser.error("-n must be between 1 and 1000")
    with get_session_factory()() as db:
        lines = latest_lines(db, args.n)
    print("\n".join(lines) if lines else "The audit log is empty.")


if __name__ == "__main__":
    main()
