"""Schedule version bookkeeping (SRS 6.5 rules 1 and 5), against the database."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.modules.scheduling.models import ScheduleVersion, SourceType
from app.modules.scheduling.occurrences import generate_occurrences
from app.modules.scheduling.schemas import Schedule
from app.modules.scheduling.versions import (
    close_version,
    patient_timezone,
    replace_version,
    start_first_version,
    versions_by_source,
)

MED = SourceType.DOCTOR_MEDICATION


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


def schedule(*times: str) -> Schedule:
    return Schedule(kind="fixed_times", times=list(times), start_date="2027-01-10")


def test_edit_keeps_the_past_and_close_ends_the_future(db_session):
    source = uuid.uuid4()
    start_first_version(
        db_session, MED, source, schedule("08:00", "20:00"), "Africa/Cairo", utc(2027, 1, 10)
    )
    db_session.flush()
    number = replace_version(
        db_session, MED, source, schedule("09:00"), "Africa/Cairo", utc(2027, 1, 11, 12)
    )
    db_session.flush()
    close_version(db_session, MED, source, utc(2027, 1, 13, 12))
    db_session.flush()

    assert number == 2
    versions = versions_by_source(db_session, MED, [source])[source]
    assert [(v.version, v.effective_from, v.effective_to) for v in versions] == [
        (1, utc(2027, 1, 10), utc(2027, 1, 11, 12)),
        (2, utc(2027, 1, 11, 12), utc(2027, 1, 13, 12)),
    ]
    found = generate_occurrences(versions, utc(2027, 1, 10), utc(2027, 1, 20))
    assert [o.scheduled_at for o in found] == [
        utc(2027, 1, 10, 6),
        utc(2027, 1, 10, 18),
        utc(2027, 1, 11, 6),
        utc(2027, 1, 12, 7),
        utc(2027, 1, 13, 7),
    ]


def test_close_without_an_open_version_does_nothing(db_session):
    close_version(db_session, MED, uuid.uuid4(), utc(2027, 1, 1))
    db_session.flush()


def test_versions_by_source_groups_and_handles_empty_input(db_session):
    a, b = uuid.uuid4(), uuid.uuid4()
    for source in (a, b):
        start_first_version(
            db_session, MED, source, schedule("08:00"), "Africa/Cairo", utc(2027, 1, 1)
        )
    db_session.flush()

    grouped = versions_by_source(db_session, MED, [a, b])
    assert set(grouped) == {a, b}
    assert versions_by_source(db_session, MED, []) == {}
    # Another source type with the same id is not mixed in.
    assert versions_by_source(db_session, SourceType.PERSONAL_REMINDER, [a]) == {}
    stored = db_session.scalar(select(ScheduleVersion).where(ScheduleVersion.source_id == a))
    assert stored.schedule["times"] == ["08:00"]


def test_patient_timezone(db_session, create_user):
    patient = create_user(role="patient")
    assert patient_timezone(db_session, patient.user.id) == "Africa/Cairo"
