"""The referral state machine (FR-048–FR-051, FR-056, FR-056a; M6 point A).

Every status change goes through ensure_allowed(). A move that is not in TRANSITIONS is
refused with 409 invalid_transition, whoever asks. *Who* the caller is (the patient of
this referral, its referring doctor, its physiotherapist) has already been checked by
the access policy (core/access.py) before we get here; this table only adds "and in
this status, that person may make this move".

    awaiting_patient_consent ──patient consents──▶ pending ──physio accepts──▶ accepted
            │                                        │                        │
            ├─patient declines / doctor cancels      ├─physio rejects         ├─plan completed
            ▼                                        ▼   (reason)             ▼
        cancelled ◀──────── doctor cancels ───── rejected                 completed
            ▲
            └── patient ends ("End rehabilitation") or the system, from any open status

"system" means a cascade, not a person: the patient revoked the referring doctor's
rehabilitation scope, the relationship ended, or an account was deactivated (gap check,
M6 record). rejected, cancelled and completed are final.
"""

from typing import Literal

from app.core.errors import ApiError
from app.modules.rehab.models import ReferralStatus as S

Actor = Literal["patient", "doctor", "physiotherapist", "system"]

TRANSITIONS: dict[tuple[S, S], frozenset[Actor]] = {
    (S.AWAITING_PATIENT_CONSENT, S.PENDING): frozenset({"patient"}),
    (S.AWAITING_PATIENT_CONSENT, S.CANCELLED): frozenset({"patient", "doctor", "system"}),
    (S.PENDING, S.ACCEPTED): frozenset({"physiotherapist"}),
    (S.PENDING, S.REJECTED): frozenset({"physiotherapist"}),
    (S.PENDING, S.CANCELLED): frozenset({"doctor", "system"}),
    (S.ACCEPTED, S.COMPLETED): frozenset({"physiotherapist"}),
    (S.ACCEPTED, S.CANCELLED): frozenset({"patient", "system"}),
}


def is_allowed(current: str, target: str, actor: Actor) -> bool:
    return actor in TRANSITIONS.get((S(current), S(target)), frozenset())


def refuse(current: str, target: str) -> ApiError:
    return ApiError(
        409,
        "invalid_transition",
        "This referral cannot change to that status now.",
        {"status": str(current), "requested": str(target)},
    )


def ensure_allowed(current: str, target: str, actor: Actor) -> None:
    if not is_allowed(current, target, actor):
        raise refuse(current, target)
