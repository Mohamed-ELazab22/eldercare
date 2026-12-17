"""Rules shared by every kind of medical record (BR-001, BR-013, BR-015).

The router has already run the access policy (identity, role, relationship, consent
scope) before any function here is called. What is left is ownership: who recorded the
entry. Audit rows name the table as the section and never carry medical content.
"""

import uuid
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.access import deny
from app.core.database import Base
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.profiles.models import PatientProfile, ProviderProfile
from app.modules.records.schemas import RecorderOut


def audit_read(db: Session, user: User, patient_id: uuid.UUID, model: type[Base]) -> None:
    """Record that a doctor read one section of a patient's records (BR-015).

    Call it after loading the data and before returning it: it commits here, so if the
    audit row cannot be saved the request fails and the doctor gets no data. Patients
    reading their own records are not logged.
    """
    if user.id == patient_id:
        return
    audit.record(
        db,
        actor_id=user.id,
        action="record.viewed",
        resource_type="patient",
        resource_id=patient_id,
        details={"section": model.__tablename__},
    )
    db.commit()


def audit_change(db: Session, user: User, action: str, entry: Any) -> None:
    """Add the audit row of a create, edit, delete or download. The caller commits it
    together with the change."""
    audit.record(
        db,
        actor_id=user.id,
        action=action,
        resource_type=entry.__tablename__,
        resource_id=entry.id,
        details={"patient_id": str(entry.patient_id)},
    )


def ensure_recorder(user: User, entry: Any) -> None:
    """Only the person who recorded an entry may change or delete it (BR-013, BR-014)."""
    if entry.recorder_id != user.id:
        raise deny(
            user,
            "not_recorder",
            resource_type=entry.__tablename__,
            resource_id=entry.id,
            details={"operation": "write", "patient_id": str(entry.patient_id)},
            code="not_recorder",
            message="Only the person who recorded this can change it.",
        )


def own_entry(
    db: Session, user: User, model: type[Base], patient_id: uuid.UUID, entry_id: uuid.UUID
) -> Any:
    """Lock and return one entry of this patient that `user` recorded.

    An entry of another patient looks like a missing one (404), so ids cannot be probed.
    """
    entry = db.scalar(
        select(model).where(model.id == entry_id, model.patient_id == patient_id).with_for_update()
    )
    if entry is None:
        raise ApiError(404, "record_not_found", "This record was not found.")
    ensure_recorder(user, entry)
    return entry


def apply_changes(db: Session, user: User, entry: Any, changes: dict[str, Any]) -> None:
    for field, value in changes.items():
        setattr(entry, field, value)
    audit_change(db, user, "record.updated", entry)
    db.commit()


def save_new[Out: BaseModel](db: Session, user: User, entry: Any, schema: type[Out]) -> Out:
    db.add(entry)
    db.flush()  # creates the id, which the audit row needs
    audit_change(db, user, "record.created", entry)
    db.commit()
    return to_out(db, schema, [entry])[0]


def patient_today(db: Session, patient_id: uuid.UUID) -> date:
    """Today's date where the patient lives. Just after midnight in Cairo the UTC date is
    still yesterday, so a UTC check would refuse "today"."""
    timezone = db.scalar(
        select(PatientProfile.timezone).where(PatientProfile.user_id == patient_id)
    )
    return datetime.now(ZoneInfo(timezone)).date()


def ensure_not_future(db: Session, patient_id: uuid.UUID, value: date | None) -> None:
    if value is not None and value > patient_today(db, patient_id):
        raise ApiError(422, "date_in_future", "The date cannot be in the future.")


def to_out[Out: BaseModel](db: Session, schema: type[Out], rows: Sequence[Any]) -> list[Out]:
    """Build response items, each labelled with who recorded it (FR-019, BR-011). Names are
    loaded in two queries for the whole list, not one per row."""
    ids = {row.recorder_id for row in rows}
    names: dict[uuid.UUID, str] = {}
    for profile in (PatientProfile, ProviderProfile):
        query = select(profile.user_id, profile.full_name).where(profile.user_id.in_(ids))
        names.update({user_id: full_name for user_id, full_name in db.execute(query)})

    fields = [name for name in schema.model_fields if name != "recorder"]
    return [
        schema(
            **{name: getattr(row, name) for name in fields},
            recorder=RecorderOut(
                user_id=row.recorder_id,
                role=row.recorder_role,
                full_name=names[row.recorder_id],
            ),
        )
        for row in rows
    ]
