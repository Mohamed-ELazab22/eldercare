"""Central access policy (ADR-011, NFR-004). Every protected endpoint depends on it.

The policy checks, in order: identity, role, relationship or accepted referral, consent
scope, ownership, operation.

- identity: a valid access token for an existing, active user whose token_version still
  matches (so password change and deactivation end sessions on the next request);
- role: the endpoint is allowed for the user's role (require_roles); a doctor or
  physiotherapist whose account is still pending approval is refused here and in every
  helper below (ADR-042, FR-007a);
- relationship, scope, ownership, operation: require_access() for anything that belongs
  to a patient. A patient reaches only their own data; a doctor needs an ACTIVE care
  relationship and, for a data category, an active consent for its scope (BR-002);
  a physiotherapist never passes require_access(): they reach a patient's data only
  through one referral, with require_referral() below (BR-003, M6).

Every 403 goes through deny(): it writes an "access.denied" audit row in its own short
transaction (audit.record_independently) and returns the error to raise. The request's
own session is never committed on a denial; it is rolled back when the request ends.
Because the checks read the database on every request, a revoked scope or an ended
relationship takes effect on the very next request (FR-015).
"""

import uuid
from collections.abc import Callable
from enum import StrEnum
from typing import Annotated, Literal

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.database import get_db
from app.core.errors import ApiError
from app.core.roles import PROVIDER_ROLES, Role
from app.core.scopes import Scope
from app.core.security import InvalidTokenError, decode_access_token
from app.modules.auth.models import User
from app.modules.care.models import (
    CareRelationship,
    ConsentRecord,
    RelationshipStatus,
)
from app.modules.instructions.models import Instruction, InstructionStatus, RecipientRole
from app.modules.notifications.models import Notification
from app.modules.profiles.models import ProviderProfile, VerificationStatus
from app.modules.rehab.models import Referral, ReferralStatus

Operation = Literal["read", "write"]

# auto_error=False: we return our own standard error instead of FastAPI's default.
# In /docs this shows an "Authorize" button where you paste an access token.
_bearer = HTTPBearer(auto_error=False, description="Paste the access_token from /auth/login.")


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    # 401s are not audited: there is no verified identity to record.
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


def deny(
    user: User,
    reason: str,
    *,
    resource_type: str,
    resource_id: uuid.UUID | None = None,
    details: dict[str, str] | None = None,
    message: str = "You do not have access to this.",
    code: str = "forbidden",
) -> ApiError:
    """Record an access denial in the audit log (its own transaction) and return the 403
    error for the caller to raise:  raise deny(user, "reason", resource_type=...).

    `code` is the machine-readable error code the client sees (default "forbidden")."""
    audit.record_independently(
        actor_id=user.id,
        action="access.denied",
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=audit.Outcome.DENIED,
        details={"reason": reason, **(details or {})},
    )
    return ApiError(403, code, message)


def _route_details(request: Request) -> dict[str, str]:
    """Method and route template, e.g. "/api/v1/patients/{patient_id}/profile", so the audit
    row names the endpoint without copying real ids or query text from the URL."""
    route = request.scope.get("route")
    template = getattr(route, "path", None)
    if template is None:
        return {"method": request.method, "route": "unknown"}
    # The matched route knows only its own part of the path (routers are nested), so the
    # prefix segments (/api/v1) come from the real URL and the rest from the template.
    url_segments = request.url.path.rstrip("/").split("/")
    template_segments = template.rstrip("/").split("/")[1:]
    prefix = url_segments[: len(url_segments) - len(template_segments)]
    return {"method": request.method, "route": "/".join(prefix + template_segments)}


# --- clinician approval (ADR-042, FR-007a) ---------------------------------------------------

PENDING_MESSAGE = "Your account is waiting for approval."


def is_pending_clinician(db: Session, user: User) -> bool:
    """True for a doctor or physiotherapist whose account is not approved yet. Read from
    the database on every request, so an approval works on the very next request."""
    if user.role not in PROVIDER_ROLES:
        return False
    status = db.scalar(
        select(ProviderProfile.verification_status).where(ProviderProfile.user_id == user.id)
    )
    return status != VerificationStatus.APPROVED


def deny_pending(
    user: User,
    *,
    resource_type: str,
    resource_id: uuid.UUID | None = None,
    details: dict[str, str] | None = None,
) -> ApiError:
    """The audited 403 for a pending clinician; the app shows a calm "waiting for
    approval" message for the code "clinician_pending"."""
    return deny(
        user,
        "clinician_pending",
        resource_type=resource_type,
        resource_id=resource_id,
        details=details,
        message=PENDING_MESSAGE,
        code="clinician_pending",
    )


def require_roles(*roles: Role, allow_pending: bool = False) -> Callable[..., User]:
    """Dependency factory: allow only the given roles (the role comes from the database,
    not from the token).

    A pending clinician is refused too (ADR-042), unless allow_pending=True: only for the
    clinician's own account, such as completing the profile, never for patient data."""
    allowed = frozenset(roles)

    def dependency(
        user: CurrentUser, request: Request, db: Annotated[Session, Depends(get_db)]
    ) -> User:
        if user.role not in allowed:
            raise deny(
                user,
                "role_not_allowed",
                resource_type="endpoint",
                details=_route_details(request),
                message="Your role is not allowed to do this.",
            )
        if not allow_pending and is_pending_clinician(db, user):
            raise deny_pending(user, resource_type="endpoint", details=_route_details(request))
        return user

    return dependency


def active_relationship(
    db: Session, patient_id: uuid.UUID, doctor_id: uuid.UUID
) -> CareRelationship | None:
    return db.scalar(
        select(CareRelationship).where(
            CareRelationship.patient_id == patient_id,
            CareRelationship.doctor_id == doctor_id,
            CareRelationship.status == RelationshipStatus.ACTIVE,
        )
    )


def has_active_consent(db: Session, relationship_id: uuid.UUID, scope: Scope) -> bool:
    return (
        db.scalar(
            select(ConsentRecord.id).where(
                ConsentRecord.relationship_id == relationship_id,
                ConsentRecord.scope == scope,
                ConsentRecord.revoked_at.is_(None),
            )
        )
        is not None
    )


def has_scope(db: Session, patient_id: uuid.UUID, doctor_id: uuid.UUID, scope: Scope) -> bool:
    """Whether the doctor may read this scope of the patient now: an active relationship
    with the scope consented. For data used inside another feature (the safety check
    reads allergies, `medical_records`, only when this is true; ADR-034)."""
    relationship = active_relationship(db, patient_id, doctor_id)
    return relationship is not None and has_active_consent(db, relationship.id, scope)


def require_access(
    db: Session,
    user: User,
    patient_id: uuid.UUID,
    scope: Scope | None = None,
    operation: Operation = "read",
    request: Request | None = None,
) -> CareRelationship | None:
    """Allow `user` to `operation` the data of patient `patient_id` in `scope`, or raise 403.

    scope=None means data that needs a relationship but no consent scope (the basic
    profile, SRS 6.3). Reading and writing need the same relationship and scope (FR-017);
    record-specific rules (e.g. a patient never edits doctor-entered fields, BR-005) stay
    in the record's own service. Returns the doctor's relationship, or None for a patient.

    An unknown patient id is denied exactly like an unrelated one, so the API never
    reveals which ids exist.
    """
    details: dict[str, str] = {"operation": operation}
    if request is not None:
        details.update(_route_details(request))  # which endpoint was refused
    if scope is not None:
        details["scope"] = scope

    if user.role == Role.PATIENT:
        if user.id == patient_id:
            return None
        raise deny(
            user, "not_own_record", resource_type="patient", resource_id=patient_id, details=details
        )

    if is_pending_clinician(db, user):  # ADR-042
        raise deny_pending(user, resource_type="patient", resource_id=patient_id, details=details)

    if user.role == Role.DOCTOR:
        relationship = active_relationship(db, patient_id, user.id)
        if relationship is None:
            raise deny(
                user,
                "no_active_relationship",
                resource_type="patient",
                resource_id=patient_id,
                details=details,
            )
        if scope is not None and not has_active_consent(db, relationship.id, scope):
            raise deny(
                user,
                "scope_not_granted",
                resource_type="patient",
                resource_id=patient_id,
                details=details,
                message="The patient has not shared this information with you.",
            )
        return relationship

    # Physiotherapists never use the patient-wide endpoints: everything they may see
    # belongs to one referral and is reached through require_referral() (BR-003).
    raise deny(
        user,
        "physiotherapist_patient_endpoint",
        resource_type="patient",
        resource_id=patient_id,
        details=details,
    )


def patient_access(
    scope: Scope | None = None, operation: Operation = "read"
) -> Callable[..., uuid.UUID]:
    """Dependency factory for routes with a {patient_id} path parameter: runs
    require_access() before the endpoint body and returns the checked patient id."""

    def dependency(
        patient_id: uuid.UUID,
        user: CurrentUser,
        db: Annotated[Session, Depends(get_db)],
        request: Request,
    ) -> uuid.UUID:
        require_access(db, user, patient_id, scope, operation, request)
        return patient_id

    return dependency


# --- referrals (M6; FR-047–FR-056a, BR-003, BR-004; M6 points C and G) ------------------


class ReferralView(StrEnum):
    """How much of one referral a caller may see.

    FULL: the patient; a doctor with an active relationship and the rehabilitation scope;
          the physiotherapist while the referral is accepted.
    PREVIEW: the physiotherapist before acceptance (pending), and after rejecting it or
          after a cancellation that came before acceptance: reason, goals and
          precautions only, no patient name (Limited Referral Preview, FR-049).
    PLAN_AND_REPORTS: the physiotherapist after completion: the plan and their reports,
          read-only; no documents, no patient details.
    REPORTS_ONLY: the physiotherapist after an accepted referral was cancelled (the
          patient ended it or revoked the doctor's scope): only the reports they wrote.
    """

    FULL = "full"
    PREVIEW = "preview"
    PLAN_AND_REPORTS = "plan_and_reports"
    REPORTS_ONLY = "reports_only"


ReferralAction = Literal[
    "read",  # the referral itself, at the caller's view
    "read_plan",  # plan, exercises, occurrences and answers
    "read_reports",
    "consent",  # patient: consent / decline / end
    "answer",  # patient: answer an exercise occurrence
    "cancel",  # referring doctor
    "comment",  # referring doctor, on a report
    "respond",  # physiotherapist: accept / reject
    "manage",  # physiotherapist: plan, exercises, reports
    "download",  # physiotherapist: a document shared through the referral
    "instruct",  # referring doctor: write an instruction to the physiotherapist (M7)
    "read_instructions",  # referring doctor or physiotherapist: instructions of the referral
    "read_progress",  # physiotherapist: the Patient progress parts of this referral (M8)
]

# Which view each read needs. Writes are decided by who the caller is (_ACTORS below);
# whether the referral's status allows the write is the service's 409, not a 403.
_READ_NEEDS: dict[str, frozenset[ReferralView]] = {
    "read": frozenset(ReferralView),
    "read_plan": frozenset({ReferralView.FULL, ReferralView.PLAN_AND_REPORTS}),
    "read_reports": frozenset(
        {ReferralView.FULL, ReferralView.PLAN_AND_REPORTS, ReferralView.REPORTS_ONLY}
    ),
    "download": frozenset({ReferralView.FULL}),
    "instruct": frozenset({ReferralView.FULL}),
    "read_instructions": frozenset({ReferralView.FULL, ReferralView.PLAN_AND_REPORTS}),
    "read_progress": frozenset({ReferralView.FULL}),
}
_ACTORS: dict[str, str] = {
    "consent": "patient",
    "answer": "patient",
    "cancel": "referring_doctor",
    "comment": "referring_doctor",
    "respond": "physiotherapist",
    "manage": "physiotherapist",
    "download": "physiotherapist",
    "instruct": "referring_doctor",
    "read_instructions": "professional",
    "read_progress": "physiotherapist",
}


def referral_view(db: Session, user: User, referral: Referral) -> ReferralView | None:
    """The caller's view of this referral, or None for no access at all."""
    if user.role == Role.PATIENT:
        return ReferralView.FULL if referral.patient_id == user.id else None
    if user.role == Role.DOCTOR:
        relationship = active_relationship(db, referral.patient_id, user.id)
        if relationship is not None and has_active_consent(
            db, relationship.id, Scope.REHABILITATION
        ):
            return ReferralView.FULL
        return None
    if referral.physiotherapist_id != user.id:
        return None
    status = referral.status
    if status == ReferralStatus.AWAITING_PATIENT_CONSENT:
        return None  # hidden until the patient consents (FR-048)
    if status == ReferralStatus.ACCEPTED:
        return ReferralView.FULL
    if status == ReferralStatus.COMPLETED:
        return ReferralView.PLAN_AND_REPORTS
    if referral.accepted_at is not None:  # cancelled after acceptance
        return ReferralView.REPORTS_ONLY
    return ReferralView.PREVIEW  # pending, rejected, or cancelled before acceptance


def require_referral(
    db: Session,
    user: User,
    referral_id: uuid.UUID,
    action: ReferralAction,
    request: Request | None = None,
    lock: bool = False,
) -> tuple[Referral, ReferralView]:
    """Load one referral and allow `action` on it, or raise 403 (audited).

    An unknown id, someone else's referral and a referral the physiotherapist may not
    see yet all get the same 403, so ids cannot be probed. lock=True takes a row lock
    (SELECT ... FOR UPDATE) for actions that change the referral or its plan."""
    query = select(Referral).where(Referral.id == referral_id)
    if lock:
        query = query.with_for_update()
    referral = db.scalar(query)
    details: dict[str, str] = {"operation": action}
    if request is not None:
        details.update(_route_details(request))

    def refuse(reason: str) -> ApiError:
        return deny(
            user, reason, resource_type="referral", resource_id=referral_id, details=details
        )

    if is_pending_clinician(db, user):  # ADR-042
        raise deny_pending(user, resource_type="referral", resource_id=referral_id, details=details)
    if referral is None:
        raise refuse("unknown_referral")
    view = referral_view(db, user, referral)
    if view is None:
        raise refuse("no_referral_access")
    needed = _READ_NEEDS.get(action)
    if needed is not None and view not in needed:
        raise refuse("referral_view_too_limited")
    actor = _ACTORS.get(action)
    if actor == "patient" and user.id != referral.patient_id:
        raise refuse("not_referral_patient")
    if actor == "referring_doctor" and user.id != referral.doctor_id:
        raise refuse("not_referring_doctor")
    if actor == "physiotherapist" and user.id != referral.physiotherapist_id:
        raise refuse("not_referral_physiotherapist")
    if actor == "professional" and user.id not in (referral.doctor_id, referral.physiotherapist_id):
        raise refuse("not_referral_professional")
    return referral, view


# --- instructions (M7; FR-057–FR-063; M7 record, decision 1) -------------------------------

InstructionAction = Literal["read", "revise", "voice"]


def require_instruction(
    db: Session,
    user: User,
    instruction_id: uuid.UUID,
    action: InstructionAction,
    request: Request | None = None,
    lock: bool = False,
) -> Instruction:
    """Load one instruction and allow `action` on it, or raise 403 (audited).

    - The author doctor reads and revises it, and handles its voice recording ("voice":
      status, transcript, draft, approve, reject), while their care relationship with the
      patient is active (an instruction is the doctor's own writing, so no consent scope
      is needed). Whether a revision is allowed now (e.g. the referral is still
      accepted) is the service's 409.
    - The recipient reads the approved version only: the patient, for an instruction
      addressed to them (also after the relationship ended: it was delivered); the
      physiotherapist, for one addressed to them while the referral is accepted or
      completed (FR-050). A draft or rejected instruction is never shown to a recipient
      (FR-063).
    Unknown ids and other people's instructions get the same 403.
    """
    query = select(Instruction).where(Instruction.id == instruction_id)
    if lock:
        query = query.with_for_update()
    instruction = db.scalar(query)
    details: dict[str, str] = {"operation": action}
    if request is not None:
        details.update(_route_details(request))

    def refuse(reason: str) -> ApiError:
        return deny(
            user, reason, resource_type="instruction", resource_id=instruction_id, details=details
        )

    if is_pending_clinician(db, user):  # ADR-042
        raise deny_pending(
            user, resource_type="instruction", resource_id=instruction_id, details=details
        )
    if instruction is None:
        raise refuse("unknown_instruction")
    if user.role == Role.DOCTOR:
        if instruction.doctor_id != user.id:
            raise refuse("not_instruction_author")
        if active_relationship(db, instruction.patient_id, user.id) is None:
            raise refuse("no_active_relationship")
        return instruction
    if action != "read":
        raise refuse("not_instruction_author")
    if instruction.status != InstructionStatus.APPROVED:
        raise refuse("instruction_not_delivered")
    if user.role == Role.PATIENT:
        if (
            instruction.recipient_role == RecipientRole.PATIENT
            and instruction.patient_id == user.id
        ):
            return instruction
        raise refuse("not_instruction_recipient")
    referral = (
        db.get(Referral, instruction.referral_id) if instruction.referral_id is not None else None
    )
    if (
        referral is not None
        and instruction.recipient_role == RecipientRole.PHYSIOTHERAPIST
        and referral.physiotherapist_id == user.id
        and referral_view(db, user, referral) in (ReferralView.FULL, ReferralView.PLAN_AND_REPORTS)
    ):
        return instruction
    raise refuse("not_instruction_recipient")


# --- notifications (M8; FR-069) --------------------------------------------------------------


def require_notification(
    db: Session, user: User, notification_id: uuid.UUID, request: Request | None = None
) -> Notification:
    """A notification is read and marked only by the person it was sent to. Unknown ids
    and other people's notifications get the same 403 (audited)."""
    notification = db.get(Notification, notification_id)
    if notification is None or notification.user_id != user.id:
        details: dict[str, str] = {"operation": "write"}
        if request is not None:
            details.update(_route_details(request))
        raise deny(
            user,
            "not_own_notification",
            resource_type="notification",
            resource_id=notification_id,
            details=details,
        )
    return notification
