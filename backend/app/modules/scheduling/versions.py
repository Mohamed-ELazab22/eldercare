"""Keeping a record's schedule versions (SRS 6.5 rules 1 and 5).

These helpers only add rows to the caller's session; the caller commits them together
with the change to the record itself, so a record and its versions never disagree.
The caller must hold a lock on the record (SELECT ... FOR UPDATE) before replacing or
closing a version, so two edits at the same moment cannot both open a new version
(the partial unique index would refuse the second one anyway).
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.profiles.models import PatientProfile
from app.modules.scheduling.models import ScheduleVersion, SourceType
from app.modules.scheduling.schemas import Schedule


def patient_timezone(db: Session, patient_id: uuid.UUID) -> str:
    return db.scalar(select(PatientProfile.timezone).where(PatientProfile.user_id == patient_id))


def _open_version(db: Session, source_type: SourceType, source_id: uuid.UUID) -> ScheduleVersion:
    return db.scalar(
        select(ScheduleVersion).where(
            ScheduleVersion.source_type == source_type,
            ScheduleVersion.source_id == source_id,
            ScheduleVersion.effective_to.is_(None),
        )
    )


def start_first_version(
    db: Session,
    source_type: SourceType,
    source_id: uuid.UUID,
    schedule: Schedule,
    timezone: str,
    now: datetime,
) -> None:
    """Version 1 applies from the moment the record is created (rule 1)."""
    db.add(
        ScheduleVersion(
            source_type=source_type,
            source_id=source_id,
            version=1,
            schedule=schedule.stored(),
            timezone=timezone,
            effective_from=now,
        )
    )


def replace_version(
    db: Session,
    source_type: SourceType,
    source_id: uuid.UUID,
    schedule: Schedule,
    timezone: str,
    now: datetime,
) -> int:
    """End the current version now and start the next one; returns its number."""
    current = _open_version(db, source_type, source_id)
    current.effective_to = now
    db.flush()  # the old version must be closed before the new one is inserted
    number = current.version + 1
    db.add(
        ScheduleVersion(
            source_type=source_type,
            source_id=source_id,
            version=number,
            schedule=schedule.stored(),
            timezone=timezone,
            effective_from=now,
        )
    )
    return number


def close_version(
    db: Session, source_type: SourceType, source_id: uuid.UUID, now: datetime
) -> None:
    """End the current version now (stop or delete): no occurrences after this moment."""
    current = _open_version(db, source_type, source_id)
    if current is not None:
        current.effective_to = now


def versions_by_source(
    db: Session, source_type: SourceType, source_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, list[ScheduleVersion]]:
    """All versions of the given records, oldest first, in one query."""
    ids = list(source_ids)
    result: dict[uuid.UUID, list[ScheduleVersion]] = defaultdict(list)
    if not ids:
        return result
    rows = db.scalars(
        select(ScheduleVersion)
        .where(ScheduleVersion.source_type == source_type, ScheduleVersion.source_id.in_(ids))
        .order_by(ScheduleVersion.source_id, ScheduleVersion.version)
    )
    for row in rows:
        result[row.source_id].append(row)
    return result
