"""Instructions: writing, revising and reading (FR-057, FR-062, FR-063, FR-050).

Every request first passes `core/access.py` (require_access, require_referral or
require_instruction); this module adds the state rules (409) and builds the answers.
"""

import uuid

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import access, audit, clock
from app.core.errors import ApiError
from app.core.roles import Role
from app.modules.auth.models import User
from app.modules.instructions.models import (
    CONTENT_FIELDS,
    Instruction,
    InstructionStatus,
    InstructionVersion,
    Origin,
    RecipientRole,
)
from app.modules.instructions.schemas import (
    InstructionContent,
    InstructionCreate,
    InstructionList,
    InstructionOut,
    PersonOut,
    VersionOut,
)
from app.modules.notifications import service as notifications
from app.modules.profiles.models import ProviderProfile
from app.modules.rehab.models import Referral, ReferralStatus


def content_dict(content: InstructionContent) -> dict[str, str | None]:
    return {name: getattr(content, name) for name in CONTENT_FIELDS}


def _version_out(version: InstructionVersion) -> VersionOut:
    return VersionOut(
        version_number=version.version_number,
        content=InstructionContent.model_construct(**version.content),
        is_approved=version.is_approved,
        approved_at=version.approved_at,
        created_at=version.created_at,
    )


def _name(db: Session, user_id: uuid.UUID) -> str:
    profile = db.get(ProviderProfile, user_id)
    return profile.full_name if profile is not None else ""


def instruction_out(db: Session, user: User, instruction: Instruction) -> InstructionOut:
    """The author sees every version; a recipient sees only the current approved one."""
    current = (
        db.get(InstructionVersion, instruction.current_version_id)
        if instruction.current_version_id is not None
        else None
    )
    history = None
    draft = None
    if user.id == instruction.doctor_id:
        versions = list(
            db.scalars(
                select(InstructionVersion)
                .where(InstructionVersion.instruction_id == instruction.id)
                .order_by(InstructionVersion.version_number.desc())
            )
        )
        history = [_version_out(v) for v in versions]
        if instruction.status == InstructionStatus.DRAFT and versions:
            if not versions[0].is_approved:
                draft = history[0]
    return InstructionOut(
        id=instruction.id,
        patient_id=instruction.patient_id,
        doctor=PersonOut(user_id=instruction.doctor_id, full_name=_name(db, instruction.doctor_id)),
        recipient_role=instruction.recipient_role,
        referral_id=instruction.referral_id,
        origin=instruction.origin,
        status=instruction.status,
        current=_version_out(current) if current is not None else None,
        draft=draft,
        history=history,
        created_at=instruction.created_at,
        updated_at=instruction.updated_at,
    )


def _audit(db: Session, user: User, action: str, instruction: Instruction, version: int) -> None:
    audit.record(
        db,
        actor_id=user.id,
        action=action,
        resource_type="instruction",
        resource_id=instruction.id,
        details={
            "patient_id": str(instruction.patient_id),
            "recipient": instruction.recipient_role,
            "version": str(version),
        },
    )
    if action in ("instruction.delivered", "instruction.revised"):
        notifications.notify_instruction(db, instruction, updated=action == "instruction.revised")


def _add_approved_version(
    db: Session, user: User, instruction: Instruction, content: InstructionContent, number: int
) -> InstructionVersion:
    version = InstructionVersion(
        instruction_id=instruction.id,
        version_number=number,
        content=content_dict(content),
        is_approved=True,
        approved_at=clock.now(),
        created_by_id=user.id,
    )
    db.add(version)
    db.flush()
    instruction.current_version_id = version.id
    instruction.status = InstructionStatus.APPROVED
    return version


def accepted_referral(
    db: Session, user: User, patient_id: uuid.UUID, referral_id: uuid.UUID, request: Request
) -> Referral:
    referral, _ = access.require_referral(db, user, referral_id, "instruct", request, lock=True)
    if referral.patient_id != patient_id:
        raise ApiError(422, "referral_not_for_patient", "This referral is for another patient.")
    if referral.status != ReferralStatus.ACCEPTED:
        raise ApiError(
            409,
            "referral_not_accepted",
            "Instructions go to the physiotherapist of an accepted referral.",
        )
    return referral


def create_plain(
    db: Session, user: User, patient_id: uuid.UUID, body: InstructionCreate, request: Request
) -> InstructionOut:
    """FR-057: a plain-text instruction, delivered at once (version 1 is approved)."""
    access.require_access(db, user, patient_id, None, "write", request)
    if body.recipient == RecipientRole.PHYSIOTHERAPIST:
        assert body.referral_id is not None  # the schema requires it
        accepted_referral(db, user, patient_id, body.referral_id, request)
    instruction = Instruction(
        patient_id=patient_id,
        doctor_id=user.id,
        recipient_role=body.recipient,
        referral_id=body.referral_id,
        origin=Origin.PLAIN_TEXT,
        status=InstructionStatus.DRAFT,  # becomes approved with its first version below
    )
    db.add(instruction)
    db.flush()
    _add_approved_version(db, user, instruction, body.content, 1)
    _audit(db, user, "instruction.delivered", instruction, 1)
    db.commit()
    db.refresh(instruction)
    return instruction_out(db, user, instruction)


def revise(
    db: Session,
    user: User,
    instruction_id: uuid.UUID,
    content: InstructionContent,
    request: Request,
) -> InstructionOut:
    """FR-062: editing a delivered instruction adds a new approved version that replaces
    the previous one for the recipient; earlier versions stay in the history."""
    instruction = access.require_instruction(db, user, instruction_id, "revise", request, lock=True)
    if instruction.status != InstructionStatus.APPROVED:
        raise ApiError(
            409, "instruction_not_delivered", "Only a delivered instruction can be revised."
        )
    if instruction.referral_id is not None:
        referral = db.get(Referral, instruction.referral_id)
        if referral is None or referral.status != ReferralStatus.ACCEPTED:
            raise ApiError(
                409,
                "referral_not_accepted",
                "Instructions go to the physiotherapist of an accepted referral.",
            )
    last = db.scalar(
        select(InstructionVersion.version_number)
        .where(InstructionVersion.instruction_id == instruction.id)
        .order_by(InstructionVersion.version_number.desc())
        .limit(1)
    )
    number = (last or 0) + 1
    _add_approved_version(db, user, instruction, content, number)
    _audit(db, user, "instruction.revised", instruction, number)
    db.commit()
    db.refresh(instruction)
    return instruction_out(db, user, instruction)


def get(db: Session, user: User, instruction_id: uuid.UUID, request: Request) -> InstructionOut:
    instruction = access.require_instruction(db, user, instruction_id, "read", request)
    return instruction_out(db, user, instruction)


def list_for_patient(
    db: Session, user: User, patient_id: uuid.UUID, request: Request
) -> InstructionList:
    """The patient: approved instructions addressed to them. A doctor (active relationship):
    the instructions they wrote for this patient, to anyone, in any state."""
    access.require_access(db, user, patient_id, None, "read", request)
    query = select(Instruction).where(Instruction.patient_id == patient_id)
    if user.role == Role.PATIENT:
        query = query.where(
            Instruction.recipient_role == RecipientRole.PATIENT,
            Instruction.status == InstructionStatus.APPROVED,
        )
    else:
        query = query.where(Instruction.doctor_id == user.id)
    rows = db.scalars(query.order_by(Instruction.updated_at.desc()))
    return InstructionList(items=[instruction_out(db, user, i) for i in rows])


def list_for_referral(
    db: Session, user: User, referral_id: uuid.UUID, request: Request
) -> InstructionList:
    """The physiotherapist: approved instructions addressed to them for this referral
    (FR-050). The referring doctor: the ones they wrote for it, in any state."""
    referral, _ = access.require_referral(db, user, referral_id, "read_instructions", request)
    query = select(Instruction).where(Instruction.referral_id == referral.id)
    if user.id == referral.physiotherapist_id:
        query = query.where(Instruction.status == InstructionStatus.APPROVED)
    else:
        query = query.where(Instruction.doctor_id == user.id)
    rows = db.scalars(query.order_by(Instruction.updated_at.desc()))
    return InstructionList(items=[instruction_out(db, user, i) for i in rows])
