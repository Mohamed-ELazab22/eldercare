"""Approve a doctor or physiotherapist account (ADR-042, FR-007a). There is no Admin role
and no admin screen; someone with access to the server runs this command.

Run from backend/ with the virtual environment active:

    python -m app.approve_clinician --list                       # who is waiting
    python -m app.approve_clinician newdoctor@eldercare.example  # approve one account

A new clinician who signs up is "pending": they can sign in and complete their profile,
but every patient-related request is refused until they are approved. Approval lets the
account work with patients; it does NOT check qualifications (the account stays a demo
account, FR-007).

Each approval writes an audit row "clinician.approved" (no actor: the operator is not an
app user) in the same transaction as the change. Approving an account that is already
approved changes nothing and writes nothing.
"""

import argparse
import sys
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.database import get_session_factory
from app.core.roles import PROVIDER_ROLES
from app.modules.auth.models import AccountState, User
from app.modules.profiles.models import ProviderProfile, VerificationStatus


class ApprovalError(Exception):
    """A reason the account cannot be approved, printed for the operator."""


def pending_clinicians(db: Session) -> list[tuple[str, str, str]]:
    """(email, role, full name) of active clinicians waiting for approval, oldest first."""
    rows = db.execute(
        select(User.email, User.role, ProviderProfile.full_name)
        .join(ProviderProfile, ProviderProfile.user_id == User.id)
        .where(
            ProviderProfile.verification_status == VerificationStatus.PENDING,
            User.account_state == AccountState.ACTIVE,
        )
        .order_by(User.created_at)
    ).all()
    return [(row.email, row.role, row.full_name) for row in rows]


def approve(db: Session, email: str) -> str:
    """Approve the clinician with this email. Returns "approved" or "already approved".
    Raises ApprovalError for an unknown email, a patient, or a deactivated account."""
    # Emails are stored in lower case (a database check enforces it).
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        raise ApprovalError(f"No account with the email {email}.")
    if user.role not in PROVIDER_ROLES:
        raise ApprovalError(
            f"{user.email} is a {user.role} account; only clinicians need approval."
        )
    if not user.is_active:
        raise ApprovalError(f"{user.email} is deactivated; it cannot be approved.")
    profile = db.get(ProviderProfile, user.id, with_for_update=True)
    if profile.verification_status == VerificationStatus.APPROVED:
        return "already approved"
    profile.verification_status = VerificationStatus.APPROVED
    audit.record(
        db,
        actor_id=None,
        action="clinician.approved",
        resource_type="user",
        resource_id=user.id,
        details={"via": "approve_clinician_command"},
    )
    db.commit()
    return "approved"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Approve a doctor or physiotherapist account.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("email", nargs="?", help="the clinician's sign-up email")
    group.add_argument("--list", action="store_true", help="list accounts waiting for approval")
    args = parser.parse_args(argv)

    with get_session_factory()() as db:
        if args.list:
            waiting = pending_clinicians(db)
            if not waiting:
                print("No clinician accounts are waiting for approval.")
            for email, role, full_name in waiting:
                print(f"{email:40} {role:16} {full_name}")
            return
        try:
            result = approve(db, args.email)
        except ApprovalError as error:
            sys.exit(str(error))
    print(f"{args.email}: {result}")


if __name__ == "__main__":
    main()
