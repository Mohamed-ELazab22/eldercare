"""Audit and time helpers shared by the medication services (BR-015 as extended for M4).

Audit rows name what happened and to whom, never medication names, doses or answers.
"""

import uuid
from datetime import date
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.profiles.models import ProviderProfile
from app.modules.scheduling.schemas import Schedule
from app.modules.scheduling.versions import patient_timezone


def audit_read(db: Session, user: User, patient_id: uuid.UUID, section: str) -> None:
    """Record that a doctor read a patient's medications or adherence (section
    "medications", "personal_reminders" or "adherence").

    Call it after loading the data and before returning it: it commits here, so if the
    audit row cannot be saved the request fails and the doctor gets no data. A patient
    reading their own data is not logged."""
    if user.id == patient_id:
        return
    audit.record(
        db,
        actor_id=user.id,
        action="record.viewed",
        resource_type="patient",
        resource_id=patient_id,
        details={"section": section},
    )
    db.commit()


def audit_change(db: Session, user: User, action: str, entry: Any) -> None:
    """Add the audit row of a change; the caller commits it together with the change."""
    audit.record(
        db,
        actor_id=user.id,
        action=action,
        resource_type=entry.__tablename__,
        resource_id=entry.id,
        details={"patient_id": str(entry.patient_id)},
    )


def patient_today(db: Session, patient_id: uuid.UUID) -> date:
    """Today's date in the patient's time zone."""
    return clock.now().astimezone(ZoneInfo(patient_timezone(db, patient_id))).date()


def ensure_end_not_past(db: Session, patient_id: uuid.UUID, schedule: Schedule) -> None:
    """A new or changed schedule must not have ended already: that would describe the
    past, not something to remind about."""
    if schedule.end_date is not None and schedule.end_date < patient_today(db, patient_id):
        raise ApiError(422, "end_date_in_past", "The end date cannot be in the past.")


def provider_names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    query = select(ProviderProfile.user_id, ProviderProfile.full_name).where(
        ProviderProfile.user_id.in_(ids)
    )
    return {user_id: name for user_id, name in db.execute(query)}
