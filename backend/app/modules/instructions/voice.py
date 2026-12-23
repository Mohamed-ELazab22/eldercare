"""Voice instructions (FR-058–FR-064, NFR-010, NFR-011, NFR-013).

How a recording becomes a delivered instruction:

1. upload: the doctor sends an M4A recording. A draft voice instruction and its
   recording (status `uploaded`) are saved, and processing starts in the background, so
   the request returns at once (NFR-013).
2. `transcribing`: the speech adapter (adapters/asr.py, a Whisper model on this computer)
   turns the audio into text. The transcript is kept.
3. `structuring`: the patient's name is replaced by [PATIENT] (NFR-010), catalog medicine
   names that sound like words of the transcript are added as spelling hints, and the
   LLM is asked for the four fields. An invalid answer is asked once more. Every answer
   is kept in ai_draft_runs (FR-065).
4. `draft_ready`: the draft is an unapproved instruction version that only the doctor
   sees (FR-063). The doctor may correct the transcript and make the draft again,
   edit the draft, approve it (delivered: it becomes the current version) or reject it.
   A failure at any step shows `failed` with the step and a code; the doctor may retry,
   re-record (a new instruction) or write plain text (FR-064).

The audio file is deleted 30 days after the instruction is approved or rejected
(NFR-011); purge_expired_audio does it, at every upload and from the command
`python -m app.purge_voice_audio`.
"""

import logging
import re
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timedelta

from fastapi import Request
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.asr import AsrAdapter, AsrError
from app.adapters.llm import INSTRUCTION_PROMPT_VERSION, LlmAdapter, LlmError
from app.adapters.storage import StorageService, StoredFileMissing
from app.core import access, audit, clock
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.instructions import service
from app.modules.instructions.models import (
    MAX_AUDIO_BYTES,
    MAX_AUDIO_SECONDS,
    AiDraftRun,
    Instruction,
    InstructionStatus,
    InstructionVersion,
    Origin,
    RecipientRole,
    Transcript,
    VoiceRecording,
    VoiceStage,
    VoiceStatus,
)
from app.modules.instructions.schemas import InstructionContent, InstructionOut, VoiceOut
from app.modules.notifications import service as notifications
from app.modules.profiles.models import PatientProfile
from app.modules.rehab.models import Referral, ReferralStatus
from app.modules.safety import catalog

logger = logging.getLogger(__name__)

AUDIO_RETENTION = timedelta(days=30)  # NFR-011
STALE_AFTER = timedelta(minutes=10)
IN_PROGRESS = (VoiceStatus.UPLOADED, VoiceStatus.TRANSCRIBING, VoiceStatus.STRUCTURING)
# Medicine hints: transcript words of at least HINT_MIN_LETTERS letters, and pairs of
# neighbouring words written together (speech recognition often splits a name: "كون كور"),
# are looked up in the catalog. A product is offered to the LLM by name when it scores at
# least HINT_SCORE, or at least HINT_LOW_SCORE while clearly ahead of the next product
# (HINT_LEAD points): a misheard name such as "ماروان" for Marevan scores about 74.
HINT_MIN_LETTERS = 4
HINT_SCORE = 85
HINT_LOW_SCORE = 70
HINT_LEAD = 15
MAX_HINTS = 10
MAX_HINT_WORDS = 80

# Where the background job gets its database session: the app's session factory; tests
# replace it with their own session.
Sessions = Callable[[], AbstractContextManager[Session]]


# --- small helpers ----------------------------------------------------------------------


def _touch(recording: VoiceRecording) -> None:
    recording.updated_at = clock.now()


def _set_status(recording: VoiceRecording, status: VoiceStatus) -> None:
    recording.status = status
    recording.error_stage = None
    recording.error_code = None
    _touch(recording)


def _fail(recording: VoiceRecording, stage: VoiceStage, code: str) -> None:
    recording.status = VoiceStatus.FAILED
    recording.error_stage = stage
    recording.error_code = code
    _touch(recording)


def _stage_of(status: str) -> VoiceStage:
    return VoiceStage.STRUCTURING if status == VoiceStatus.STRUCTURING else VoiceStage.TRANSCRIPTION


def _effective(recording: VoiceRecording) -> tuple[str, str | None, str | None]:
    """(status, error_stage, error_code) as shown: a run that has not moved for 10
    minutes stopped (the server restarted mid-run) and counts as failed."""
    if recording.status in IN_PROGRESS and clock.now() - recording.updated_at > STALE_AFTER:
        return VoiceStatus.FAILED, _stage_of(recording.status), "interrupted"
    return recording.status, recording.error_stage, recording.error_code


def _transcript(db: Session, recording: VoiceRecording) -> Transcript | None:
    return db.scalar(select(Transcript).where(Transcript.recording_id == recording.id))


def _recording(db: Session, instruction: Instruction, lock: bool = False) -> VoiceRecording:
    query = select(VoiceRecording).where(VoiceRecording.instruction_id == instruction.id)
    if lock:
        query = query.with_for_update()
    recording = db.scalar(query)
    if recording is None:
        raise ApiError(409, "not_voice_instruction", "This instruction has no recording.")
    return recording


def _draft_version(db: Session, instruction: Instruction) -> InstructionVersion | None:
    latest = db.scalar(
        select(InstructionVersion)
        .where(InstructionVersion.instruction_id == instruction.id)
        .order_by(InstructionVersion.version_number.desc())
        .limit(1)
    )
    return latest if latest is not None and not latest.is_approved else None


def _require_draft(instruction: Instruction) -> None:
    if instruction.status != InstructionStatus.DRAFT:
        raise ApiError(
            409, "instruction_not_draft", "This instruction was already approved or rejected."
        )


def _require_not_running(recording: VoiceRecording) -> None:
    if _effective(recording)[0] in IN_PROGRESS:
        raise ApiError(409, "voice_processing", "The recording is still being processed.")


def _require_accepted_referral(db: Session, instruction: Instruction) -> None:
    if instruction.referral_id is None:
        return
    referral = db.get(Referral, instruction.referral_id)
    if referral is None or referral.status != ReferralStatus.ACCEPTED:
        raise ApiError(
            409,
            "referral_not_accepted",
            "Instructions go to the physiotherapist of an accepted referral.",
        )


def voice_out(db: Session, instruction: Instruction, recording: VoiceRecording) -> VoiceOut:
    status, stage, code = _effective(recording)
    transcript = _transcript(db, recording)
    return VoiceOut(
        instruction_id=instruction.id,
        status=status,
        error_stage=stage,
        error_code=code,
        duration_seconds=recording.duration_seconds,
        transcript=(transcript.edited_text or transcript.raw_text) if transcript else None,
        raw_transcript=transcript.raw_text if transcript else None,
        transcript_edited=bool(transcript and transcript.edited_text),
        asr_model=transcript.asr_model if transcript else None,
        audio_available=recording.storage_key is not None,
        created_at=recording.created_at,
        updated_at=recording.updated_at,
    )


def _audit(db: Session, user: User, action: str, instruction: Instruction, version=None) -> None:
    details = {"patient_id": str(instruction.patient_id), "recipient": instruction.recipient_role}
    if version is not None:
        details["version"] = str(version)
    audit.record(
        db,
        actor_id=user.id,
        action=action,
        resource_type="instruction",
        resource_id=instruction.id,
        details=details,
    )
    if action == "instruction.delivered":
        notifications.notify_instruction(db, instruction, updated=False)


# --- privacy and hints (NFR-010, M7 decision: catalog matcher first) --------------------


def redact_names(text: str, full_name: str) -> str:
    """Replace each part of the patient's name with [PATIENT] before the LLM sees the
    transcript. Only the profile spelling is known: a name spoken differently (for
    example an Arabic form of an English profile name) is not caught, which is why the
    doctor is also told not to say the patient's name (recorded limitation)."""
    for part in sorted(set(full_name.split()), key=len, reverse=True):
        if len(part) >= 2:
            text = re.sub(rf"(?<!\w){re.escape(part)}(?!\w)", "[PATIENT]", text, flags=re.I)
    return text


def medicine_hints(db: Session, text: str) -> list[str]:
    """Catalog names that closely match words of the transcript, so the LLM can spell
    a misheard medicine as it appears in our catalog. Uses the M5 matcher only; the
    LLM is told not to add a medicine the doctor did not mention."""
    index = catalog.load_index(db)
    words = [w for w in re.findall(r"\w+", text) if not w.isdigit()][:MAX_HINT_WORDS]
    candidates: list[str] = []
    for i, word in enumerate(words):
        joined = word + words[i + 1] if i + 1 < len(words) else ""
        for candidate in (word, joined):
            if len(candidate) >= HINT_MIN_LETTERS and candidate not in candidates:
                candidates.append(candidate)
    best: dict[str, float] = {}
    for candidate in candidates:
        matches = catalog.search(index, candidate)[:2]
        if not matches:
            continue
        top = matches[0]
        lead = top.score - (matches[1].score if len(matches) > 1 else 0.0)
        if top.score >= HINT_SCORE or (top.score >= HINT_LOW_SCORE and lead >= HINT_LEAD):
            product = top.product
            name = product.display_name
            if product.brand_name_ar:
                name = f"{name} ({product.brand_name_ar})"
            best[name] = max(best.get(name, 0.0), top.score)
    ranked = sorted(best, key=lambda n: (-best[n], n))
    return ranked[:MAX_HINTS]


def _validated(answer: object) -> InstructionContent | None:
    try:
        return InstructionContent.model_validate(answer)
    except ValidationError:
        return None


# --- the background job -----------------------------------------------------------------


def process(
    sessions: Sessions,
    asr: AsrAdapter,
    llm: LlmAdapter,
    storage: StorageService,
    recording_id: uuid.UUID,
) -> None:
    """Run the pipeline from the recording's current step. Never raises: anything
    unexpected marks the recording failed, so the doctor can retry."""
    with sessions() as db:
        try:
            _process(db, asr, llm, storage, recording_id)
        except Exception:
            logger.exception("voice processing failed")
            db.rollback()
            recording = db.get(
                VoiceRecording, recording_id, with_for_update=True, populate_existing=True
            )
            if recording is not None and recording.status in IN_PROGRESS:
                _fail(recording, _stage_of(recording.status), "internal_error")
            db.commit()


def _still_mine(db: Session, recording_id: uuid.UUID, token: datetime) -> VoiceRecording | None:
    """Lock the recording again after a slow step. If its state changed meanwhile (the
    doctor rejected the draft, or retried a run that looked interrupted), this run's
    result is dropped. `token` is updated_at as this run last set it."""
    recording = db.get(VoiceRecording, recording_id, with_for_update=True, populate_existing=True)
    if recording is None or recording.updated_at != token:
        db.rollback()
        return None
    return recording


def _process(
    db: Session,
    asr: AsrAdapter,
    llm: LlmAdapter,
    storage: StorageService,
    recording_id: uuid.UUID,
) -> None:
    recording = db.get(VoiceRecording, recording_id, with_for_update=True)
    if recording is None or recording.status not in IN_PROGRESS:
        db.rollback()
        return
    instruction = db.get(Instruction, recording.instruction_id)
    if instruction is None or instruction.status != InstructionStatus.DRAFT:
        db.rollback()
        return

    if recording.status == VoiceStatus.UPLOADED:
        _set_status(recording, VoiceStatus.TRANSCRIBING)
        db.commit()

    if recording.status == VoiceStatus.TRANSCRIBING:
        token = recording.updated_at
        key = recording.storage_key
        db.commit()  # no transaction stays open during the slow step
        try:
            if key is None:
                raise StoredFileMissing
            text = asr.transcribe(storage.read(key)).strip()
            error = None if text else "no_speech"
        except StoredFileMissing:
            text, error = "", "audio_missing"
        except AsrError as exc:
            text, error = "", exc.code
        recording = _still_mine(db, recording_id, token)
        if recording is None:
            return
        if error is not None:
            _fail(recording, VoiceStage.TRANSCRIPTION, error)
            db.commit()
            return
        transcript = _transcript(db, recording)
        if transcript is None:
            transcript = Transcript(recording_id=recording.id, raw_text=text, edited_text=None)
            db.add(transcript)
        transcript.raw_text = text
        transcript.edited_text = None
        transcript.asr_provider = asr.provider
        transcript.asr_model = asr.model_id
        _set_status(recording, VoiceStatus.STRUCTURING)
        db.commit()

    if recording.status == VoiceStatus.STRUCTURING:
        _structure(db, llm, recording_id)


def _structure(db: Session, llm: LlmAdapter, recording_id: uuid.UUID) -> None:
    recording = db.get(VoiceRecording, recording_id)
    instruction = db.get(Instruction, recording.instruction_id)
    transcript = _transcript(db, recording)
    token = recording.updated_at
    if transcript is None:  # cannot happen through the API; fail clearly anyway
        _fail(recording, VoiceStage.STRUCTURING, "no_transcript")
        db.commit()
        return
    patient = db.get(PatientProfile, instruction.patient_id)
    text = redact_names(
        transcript.edited_text or transcript.raw_text, patient.full_name if patient else ""
    )
    hints = medicine_hints(db, text)
    db.commit()

    runs: list[AiDraftRun] = []
    content = None
    error = None
    for _attempt in range(2):  # an invalid answer is asked once more
        try:
            answer = llm.structure_instruction(text, instruction.recipient_role, hints)
        except LlmError:
            runs.append(_run(llm, recording_id, None, valid=False))
            error = "llm_failed"
            break
        content = _validated(answer)
        runs.append(_run(llm, recording_id, answer if isinstance(answer, dict) else None, content))
        if content is not None:
            break
        error = "draft_empty" if _all_blank(answer) else "llm_invalid_output"

    recording = _still_mine(db, recording_id, token)
    if recording is None:
        return
    db.add_all(runs)
    if content is None:
        _fail(recording, VoiceStage.STRUCTURING, error or "llm_invalid_output")
        db.commit()
        return
    instruction = db.get(Instruction, recording.instruction_id, populate_existing=True)
    draft = _draft_version(db, instruction)
    if draft is None:
        last = db.scalar(
            select(InstructionVersion.version_number)
            .where(InstructionVersion.instruction_id == instruction.id)
            .order_by(InstructionVersion.version_number.desc())
            .limit(1)
        )
        draft = InstructionVersion(
            instruction_id=instruction.id,
            version_number=(last or 0) + 1,
            is_approved=False,
            created_by_id=instruction.doctor_id,
        )
        db.add(draft)
    draft.content = service.content_dict(content)
    _set_status(recording, VoiceStatus.DRAFT_READY)
    db.commit()


def _run(llm: LlmAdapter, recording_id: uuid.UUID, output, valid) -> AiDraftRun:
    return AiDraftRun(
        recording_id=recording_id,
        llm_provider=llm.provider,
        llm_model=llm.model_id,
        prompt_version=INSTRUCTION_PROMPT_VERSION,
        output=output,
        valid=bool(valid),
    )


def _all_blank(answer: object) -> bool:
    """A well-formed answer with every field empty: nothing in the transcript fitted."""
    return isinstance(answer, dict) and all(
        isinstance(v, str) and not v.strip() for v in answer.values()
    )


# --- requests ---------------------------------------------------------------------------


def _check_audio(data: bytes, duration_seconds: int) -> None:
    if len(data) > MAX_AUDIO_BYTES:
        raise ApiError(413, "file_too_large", "The recording is too large. The limit is 25 MB.")
    # An M4A (MPEG-4) file starts with a box whose type, at bytes 4-8, is "ftyp".
    if len(data) < 12 or data[4:8] != b"ftyp":
        raise ApiError(415, "unsupported_audio", "Send an M4A recording.")
    if not 1 <= duration_seconds <= MAX_AUDIO_SECONDS:
        raise ApiError(422, "audio_too_long", "A recording may be at most 5 minutes long.")


def upload(
    db: Session,
    storage: StorageService,
    asr: AsrAdapter,
    llm: LlmAdapter,
    user: User,
    patient_id: uuid.UUID,
    recipient: str,
    referral_id: uuid.UUID | None,
    duration_seconds: int,
    data: bytes,
    request: Request,
) -> tuple[InstructionOut, VoiceOut, uuid.UUID]:
    """FR-058: save the recording and a draft voice instruction. The caller starts
    process() in the background with the returned recording id."""
    access.require_access(db, user, patient_id, None, "write", request)
    if (recipient == RecipientRole.PHYSIOTHERAPIST) != (referral_id is not None):
        raise ApiError(
            422,
            "validation_error",
            "referral_id is required for the physiotherapist, and only then.",
        )
    if recipient == RecipientRole.PHYSIOTHERAPIST:
        service.accepted_referral(db, user, patient_id, referral_id, request)
    if not asr.enabled or not llm.enabled:
        raise ApiError(
            503,
            "voice_not_configured",
            "Voice instructions are not available on this server. Write a plain-text "
            "instruction instead.",
        )
    _check_audio(data, duration_seconds)
    purge_expired_audio(db, storage)

    instruction = Instruction(
        patient_id=patient_id,
        doctor_id=user.id,
        recipient_role=recipient,
        referral_id=referral_id,
        origin=Origin.VOICE_AI,
        status=InstructionStatus.DRAFT,
    )
    db.add(instruction)
    db.flush()
    recording = VoiceRecording(
        instruction_id=instruction.id,
        storage_key=storage.save(data),
        mime_type="audio/mp4",
        duration_seconds=duration_seconds,
        status=VoiceStatus.UPLOADED,
        updated_at=clock.now(),
    )
    try:
        db.add(recording)
        _audit(db, user, "instruction.recorded", instruction)
        db.commit()
    except Exception:
        storage.delete(recording.storage_key)
        raise
    db.refresh(instruction)
    return (
        service.instruction_out(db, user, instruction),
        voice_out(db, instruction, recording),
        recording.id,
    )


def get_voice(db: Session, user: User, instruction_id: uuid.UUID, request: Request) -> VoiceOut:
    instruction = access.require_instruction(db, user, instruction_id, "voice", request)
    return voice_out(db, instruction, _recording(db, instruction))


def retry(
    db: Session, user: User, instruction_id: uuid.UUID, request: Request
) -> tuple[VoiceOut, uuid.UUID]:
    """FR-064: run the failed step again (transcription, or structuring if the
    transcript is already there)."""
    instruction = access.require_instruction(db, user, instruction_id, "voice", request, lock=True)
    _require_draft(instruction)
    recording = _recording(db, instruction, lock=True)
    if _effective(recording)[0] != VoiceStatus.FAILED:
        raise ApiError(409, "voice_not_failed", "Only a failed recording can be retried.")
    if _transcript(db, recording) is not None:
        _set_status(recording, VoiceStatus.STRUCTURING)
    elif recording.storage_key is not None:
        _set_status(recording, VoiceStatus.TRANSCRIBING)
    else:
        raise ApiError(409, "audio_deleted", "The recording is no longer stored. Record again.")
    db.commit()
    return voice_out(db, instruction, recording), recording.id


def restructure(
    db: Session, user: User, instruction_id: uuid.UUID, transcript_text: str, request: Request
) -> tuple[VoiceOut, uuid.UUID]:
    """FR-061: save the doctor's corrected transcript and make the draft again."""
    instruction = access.require_instruction(db, user, instruction_id, "voice", request, lock=True)
    _require_draft(instruction)
    recording = _recording(db, instruction, lock=True)
    _require_not_running(recording)
    transcript = _transcript(db, recording)
    if transcript is None:
        raise ApiError(409, "no_transcript", "There is no transcript yet. Retry first.")
    transcript.edited_text = transcript_text if transcript_text != transcript.raw_text else None
    _set_status(recording, VoiceStatus.STRUCTURING)
    db.commit()
    return voice_out(db, instruction, recording), recording.id


def save_draft(
    db: Session,
    user: User,
    instruction_id: uuid.UUID,
    content: InstructionContent,
    request: Request,
) -> InstructionOut:
    """FR-061: the doctor edits the draft. It stays a draft (not delivered)."""
    instruction = access.require_instruction(db, user, instruction_id, "voice", request, lock=True)
    _require_draft(instruction)
    recording = _recording(db, instruction, lock=True)
    _require_not_running(recording)
    draft = _draft_version(db, instruction)
    if draft is None:
        raise ApiError(409, "no_draft", "There is no draft yet.")
    draft.content = service.content_dict(content)
    db.commit()
    db.refresh(instruction)
    return service.instruction_out(db, user, instruction)


def approve(
    db: Session,
    user: User,
    instruction_id: uuid.UUID,
    content: InstructionContent,
    request: Request,
) -> InstructionOut:
    """FR-061/FR-063: the doctor approves the draft with its final text; it is delivered
    and can no longer be changed (a later edit is a new version, FR-062)."""
    instruction = access.require_instruction(db, user, instruction_id, "voice", request, lock=True)
    _require_draft(instruction)
    recording = _recording(db, instruction, lock=True)
    _require_not_running(recording)
    draft = _draft_version(db, instruction)
    if draft is None:
        raise ApiError(409, "no_draft", "There is no draft yet.")
    _require_accepted_referral(db, instruction)
    now = clock.now()
    draft.content = service.content_dict(content)
    draft.is_approved = True
    draft.approved_at = now
    db.flush()
    instruction.current_version_id = draft.id
    instruction.status = InstructionStatus.APPROVED
    recording.finalized_at = now
    _audit(db, user, "instruction.delivered", instruction, draft.version_number)
    db.commit()
    db.refresh(instruction)
    return service.instruction_out(db, user, instruction)


def reject(db: Session, user: User, instruction_id: uuid.UUID, request: Request) -> InstructionOut:
    """FR-061: the doctor discards the voice draft (also used before re-recording or
    writing plain text instead). Allowed in any processing state; a run still going on
    drops its result."""
    instruction = access.require_instruction(db, user, instruction_id, "voice", request, lock=True)
    _require_draft(instruction)
    recording = _recording(db, instruction, lock=True)
    instruction.status = InstructionStatus.REJECTED
    recording.finalized_at = clock.now()
    if recording.status in IN_PROGRESS:
        _fail(recording, _stage_of(recording.status), "rejected")
    else:
        _touch(recording)
    _audit(db, user, "instruction.rejected", instruction)
    db.commit()
    db.refresh(instruction)
    return service.instruction_out(db, user, instruction)


# --- audio retention (NFR-011) ------------------------------------------------------------


def purge_expired_audio(db: Session, storage: StorageService) -> int:
    """Delete the audio of instructions approved or rejected more than 30 days ago.
    The rows are updated and committed first, then the files are deleted, so a crash
    leaves at worst an orphan file, never a row pointing at a missing file."""
    cutoff = clock.now() - AUDIO_RETENTION
    rows = list(
        db.scalars(
            select(VoiceRecording)
            .where(
                VoiceRecording.finalized_at < cutoff,
                VoiceRecording.storage_key.is_not(None),
            )
            .with_for_update(skip_locked=True)
        )
    )
    keys = []
    for recording in rows:
        keys.append(recording.storage_key)
        recording.storage_key = None
        recording.audio_deleted_at = clock.now()
    db.commit()
    for key in keys:
        try:
            storage.delete(key)
        except OSError:
            logger.warning("could not delete an expired voice recording file")
    return len(keys)
