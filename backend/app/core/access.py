"""Central access policy (ADR-011, NFR-004). Every protected endpoint depends on it.

The policy checks, in order: identity, role, relationship or accepted referral, consent
scope, ownership, operation.

- identity: a valid access token for an existing, active user whose token_version still
  matches (so password change and deactivation end sessions on the next request);
- role: the endpoint is allowed for the user's role (require_roles);
- relationship, scope, ownership, operation: require_access() for anything that belongs
  to a patient. A patient reaches only their own data; a doctor needs an ACTIVE care
  relationship and, for a data category, an active consent for its scope (BR-002);
  a physiotherapist needs an accepted referral, which arrives in M6, so for now always 403.

Every 403 goes through deny(): it writes an "access.denied" audit row in its own short
transaction (audit.record_independently) and returns the error to raise. The request's
own session is never committed on a denial; it is rolled back when the request ends.
Because the checks read the database on every request, a revoked scope or an ended
relationship takes effect on the very next request (FR-015).
"""

import uuid
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.database import get_db
from app.core.errors import ApiError
from app.core.roles import Role
from app.core.scopes import Scope
from app.core.security import InvalidTokenError, decode_access_token
from app.modules.auth.models import User
from app.modules.care.models import (
    CareRelationship,
    ConsentRecord,
    RelationshipStatus,
)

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


def require_roles(*roles: Role) -> Callable[..., User]:
    """Dependency factory: allow only the given roles (the role comes from the database,
    not from the token)."""
    allowed = frozenset(roles)

    def dependency(user: CurrentUser, request: Request) -> User:
        if user.role not in allowed:
            raise deny(
                user,
                "role_not_allowed",
                resource_type="endpoint",
                details=_route_details(request),
                message="Your role is not allowed to do this.",
            )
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

    # Physiotherapists reach patient data only through an accepted referral (BR-003),
    # which is built in M6. Until then they have no patient access at all.
    raise deny(
        user,
        "no_accepted_referral",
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
