"""Account deactivation (FR-009, ADR-015). Not reversible in the MVP.

Built in steps (M1 decision 5); each milestone adds its part with tests:
- M1: block login and end every session (this file).
- M2: end the user's active care relationships and revoke their consents.
- M6: cancel the user's referrals that are not yet accepted.
All steps run in one transaction (database design, section 10). Records are kept.
"""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.security import verify_password
from app.modules.auth.models import AccountState, User
from app.modules.auth.service import revoke_all_refresh_tokens


def deactivate_account(db: Session, user: User, password: str) -> None:
    if not verify_password(password, user.password_hash):
        raise ApiError(400, "wrong_password", "The password is incorrect.")

    user.account_state = AccountState.DEACTIVATED
    user.deactivated_at = datetime.now(UTC)
    # Invalidates every access token at once; login is refused for deactivated accounts.
    user.token_version += 1
    revoke_all_refresh_tokens(db, user.id)
    # M2: end active care relationships and revoke related consents here.
    # M6: cancel referrals that are not yet accepted here.
    db.commit()
