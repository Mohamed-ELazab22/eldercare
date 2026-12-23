"""Instruction endpoints (FR-057, FR-062, FR-063, FR-050). Access is checked in the
service, through core/access.py, before anything is read or written."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.access import CurrentUser, require_roles
from app.core.database import get_db
from app.core.roles import Role
from app.modules.auth.models import User
from app.modules.instructions import service
from app.modules.instructions.schemas import (
    InstructionCreate,
    InstructionList,
    InstructionOut,
    InstructionRevise,
)

Db = Annotated[Session, Depends(get_db)]
Doctor = Annotated[User, Depends(require_roles(Role.DOCTOR))]

patient_instructions_router = APIRouter(prefix="/patients/{patient_id}", tags=["instructions"])
referral_instructions_router = APIRouter(prefix="/referrals/{referral_id}", tags=["instructions"])
instructions_router = APIRouter(prefix="/instructions", tags=["instructions"])


@patient_instructions_router.post("/instructions", status_code=201)
def create_instruction(
    patient_id: uuid.UUID, body: InstructionCreate, user: Doctor, db: Db, request: Request
) -> InstructionOut:
    """A plain-text instruction for the patient, or for the physiotherapist of an accepted
    referral the doctor created; delivered at once (FR-057)."""
    return service.create_plain(db, user, patient_id, body, request)


@patient_instructions_router.get("/instructions")
def list_patient_instructions(
    patient_id: uuid.UUID, user: CurrentUser, db: Db, request: Request
) -> InstructionList:
    """The patient: delivered instructions addressed to them. A related doctor: the ones
    they wrote for this patient."""
    return service.list_for_patient(db, user, patient_id, request)


@referral_instructions_router.get("/instructions")
def list_referral_instructions(
    referral_id: uuid.UUID, user: CurrentUser, db: Db, request: Request
) -> InstructionList:
    """The physiotherapist: delivered instructions addressed to them for this referral.
    The referring doctor: the ones they wrote for it."""
    return service.list_for_referral(db, user, referral_id, request)


@instructions_router.get("/{instruction_id}")
def get_instruction(
    instruction_id: uuid.UUID, user: CurrentUser, db: Db, request: Request
) -> InstructionOut:
    return service.get(db, user, instruction_id, request)


@instructions_router.post("/{instruction_id}/versions", status_code=201)
def revise_instruction(
    instruction_id: uuid.UUID, body: InstructionRevise, user: Doctor, db: Db, request: Request
) -> InstructionOut:
    """A new version of a delivered instruction; it replaces the previous one for the
    recipient, and earlier versions stay in the history (FR-062)."""
    return service.revise(db, user, instruction_id, body.content, request)
