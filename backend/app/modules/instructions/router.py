"""Instruction endpoints (FR-050, FR-057–FR-064). Access is checked in the service,
through core/access.py, before anything is read or written."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.adapters.asr import AsrAdapter, get_asr
from app.adapters.llm import LlmAdapter, get_llm
from app.adapters.storage import StorageService, get_storage
from app.core.access import CurrentUser, require_roles
from app.core.database import get_db, get_session_factory
from app.core.roles import Role
from app.modules.auth.models import User
from app.modules.instructions import service, voice
from app.modules.instructions.models import MAX_AUDIO_BYTES
from app.modules.instructions.schemas import (
    InstructionCreate,
    InstructionList,
    InstructionOut,
    InstructionRevise,
    Restructure,
    VoiceOut,
)

Db = Annotated[Session, Depends(get_db)]
Doctor = Annotated[User, Depends(require_roles(Role.DOCTOR))]
Storage = Annotated[StorageService, Depends(get_storage)]
Asr = Annotated[AsrAdapter, Depends(get_asr)]
Llm = Annotated[LlmAdapter, Depends(get_llm)]


def get_voice_sessions() -> voice.Sessions:
    """Where the background voice job opens its own session (the request's session is
    closed by then). Tests replace it."""
    return get_session_factory()


VoiceSessions = Annotated[voice.Sessions, Depends(get_voice_sessions)]


class VoiceUploadOut(BaseModel):
    instruction: InstructionOut
    voice: VoiceOut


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


# --- voice instructions (FR-058–FR-064) ---------------------------------------------------


@patient_instructions_router.post("/instructions/voice", status_code=202)
def upload_voice_instruction(
    patient_id: uuid.UUID,
    file: UploadFile,
    recipient: Annotated[Literal["patient", "physiotherapist"], Form()],
    duration_seconds: Annotated[int, Form(ge=1, le=300)],
    user: Doctor,
    db: Db,
    storage: Storage,
    asr: Asr,
    llm: Llm,
    sessions: VoiceSessions,
    background: BackgroundTasks,
    request: Request,
    referral_id: Annotated[uuid.UUID | None, Form()] = None,
) -> VoiceUploadOut:
    """An M4A recording (at most 5 minutes and 25 MB) for the patient or the
    physiotherapist of an accepted referral. Returns at once; the draft is made in the
    background (poll GET /instructions/{id}/voice). Nothing is delivered until the
    doctor approves the draft."""
    data = file.file.read(MAX_AUDIO_BYTES + 1)  # one byte more shows it is too large
    instruction, state, recording_id = voice.upload(
        db,
        storage,
        asr,
        llm,
        user,
        patient_id,
        recipient,
        referral_id,
        duration_seconds,
        data,
        request,
    )
    background.add_task(voice.process, sessions, asr, llm, storage, recording_id)
    return VoiceUploadOut(instruction=instruction, voice=state)


@instructions_router.get("/{instruction_id}/voice")
def get_voice(instruction_id: uuid.UUID, user: Doctor, db: Db, request: Request) -> VoiceOut:
    """Processing status, transcript and failure details (author only)."""
    return voice.get_voice(db, user, instruction_id, request)


@instructions_router.post("/{instruction_id}/voice/retry", status_code=202)
def retry_voice(
    instruction_id: uuid.UUID,
    user: Doctor,
    db: Db,
    storage: Storage,
    asr: Asr,
    llm: Llm,
    sessions: VoiceSessions,
    background: BackgroundTasks,
    request: Request,
) -> VoiceOut:
    """Run the failed step again (FR-064)."""
    state, recording_id = voice.retry(db, user, instruction_id, request)
    background.add_task(voice.process, sessions, asr, llm, storage, recording_id)
    return state


@instructions_router.post("/{instruction_id}/voice/restructure", status_code=202)
def restructure_voice(
    instruction_id: uuid.UUID,
    body: Restructure,
    user: Doctor,
    db: Db,
    storage: Storage,
    asr: Asr,
    llm: Llm,
    sessions: VoiceSessions,
    background: BackgroundTasks,
    request: Request,
) -> VoiceOut:
    """Save the corrected transcript and make the draft again from it (FR-061)."""
    state, recording_id = voice.restructure(db, user, instruction_id, body.transcript, request)
    background.add_task(voice.process, sessions, asr, llm, storage, recording_id)
    return state


@instructions_router.put("/{instruction_id}/draft")
def save_draft(
    instruction_id: uuid.UUID, body: InstructionRevise, user: Doctor, db: Db, request: Request
) -> InstructionOut:
    """Edit the AI draft; it stays a draft, visible only to the doctor (FR-061, FR-063)."""
    return voice.save_draft(db, user, instruction_id, body.content, request)


@instructions_router.post("/{instruction_id}/approve")
def approve_draft(
    instruction_id: uuid.UUID, body: InstructionRevise, user: Doctor, db: Db, request: Request
) -> InstructionOut:
    """Approve the draft with its final text: it is delivered to the recipient (FR-061)."""
    return voice.approve(db, user, instruction_id, body.content, request)


@instructions_router.post("/{instruction_id}/reject")
def reject_draft(
    instruction_id: uuid.UUID, user: Doctor, db: Db, request: Request
) -> InstructionOut:
    """Discard the voice draft; nothing is delivered (FR-061, FR-064)."""
    return voice.reject(db, user, instruction_id, request)
