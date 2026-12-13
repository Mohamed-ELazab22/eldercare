"""/invitations and /relationships endpoints (FR-011–FR-016). Patients and doctors only;
physiotherapists reach patients through referrals (M6), so these endpoints refuse them
(audited 403)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.access import require_roles
from app.core.database import get_db
from app.core.rate_limit import code_entry_limit
from app.core.roles import Role
from app.modules.auth.models import User
from app.modules.care import invitations, relationships
from app.modules.care.schemas import (
    AcceptRequest,
    CodeRequest,
    InvitationCreate,
    InvitationList,
    InvitationOut,
    InvitationPreview,
    RelationshipList,
    RelationshipOut,
    ScopesUpdate,
)

Db = Annotated[Session, Depends(get_db)]
PatientOrDoctor = Annotated[User, Depends(require_roles(Role.PATIENT, Role.DOCTOR))]
Patient = Annotated[User, Depends(require_roles(Role.PATIENT))]

invitations_router = APIRouter(prefix="/invitations", tags=["invitations"])


@invitations_router.post("", status_code=201)
def create_invitation(body: InvitationCreate, user: PatientOrDoctor, db: Db) -> InvitationOut:
    """Create a code valid for 48 hours. A patient may attach the scopes the doctor will
    get on acceptance; a doctor's invitation carries none."""
    return invitations.create_invitation(db, user, body.proposed_scopes)


@invitations_router.get("")
def list_my_invitations(user: PatientOrDoctor, db: Db) -> InvitationList:
    """Invitations you created, newest first."""
    return invitations.list_my_invitations(db, user)


@invitations_router.post("/{invitation_id}/cancel")
def cancel_invitation(invitation_id: uuid.UUID, user: PatientOrDoctor, db: Db) -> InvitationOut:
    return invitations.cancel_invitation(db, user, invitation_id)


# The code travels in the request body, never in the URL, so it does not end up in logs.
@invitations_router.post("/preview")
@code_entry_limit
def preview_invitation(
    request: Request, body: CodeRequest, user: PatientOrDoctor, db: Db
) -> InvitationPreview:
    """See who sent a code before accepting it (FR-012)."""
    return invitations.preview_invitation(db, user, body.code)


@invitations_router.post("/accept", status_code=201)
@code_entry_limit
def accept_invitation(
    request: Request, body: AcceptRequest, user: PatientOrDoctor, db: Db
) -> RelationshipOut:
    """Accept a code. A patient accepting a doctor's code chooses the scopes here (none is
    allowed). A doctor accepting a patient's code gets the scopes the patient attached."""
    return invitations.accept_invitation(db, user, body.code, body.scopes)


@invitations_router.post("/reject", status_code=204)
@code_entry_limit
def reject_invitation(
    request: Request, body: CodeRequest, user: PatientOrDoctor, db: Db
) -> Response:
    invitations.reject_invitation(db, user, body.code)
    return Response(status_code=204)


relationships_router = APIRouter(prefix="/relationships", tags=["relationships"])


@relationships_router.get("")
def list_relationships(
    user: PatientOrDoctor,
    db: Db,
    include_ended: Annotated[bool, Query(description="Also list ended relationships")] = False,
) -> RelationshipList:
    """A patient's care team, or a doctor's patients, with the scopes granted."""
    return relationships.list_relationships(db, user, include_ended)


@relationships_router.put("/{relationship_id}/consents")
def set_consents(
    relationship_id: uuid.UUID, body: ScopesUpdate, user: Patient, db: Db
) -> RelationshipOut:
    """Patient only: replace the set of scopes this doctor has. Removed scopes are revoked,
    added scopes are granted; the change applies to the doctor's next request."""
    return relationships.set_scopes(db, user, relationship_id, body.scopes)


@relationships_router.post("/{relationship_id}/terminate")
def terminate_relationship(
    relationship_id: uuid.UUID, user: PatientOrDoctor, db: Db
) -> RelationshipOut:
    """End the relationship (patient or doctor). All its scopes are revoked at once."""
    return relationships.terminate(db, user, relationship_id)
