"""Occurrence generation (SRS 6.5 rules 1, 5 and 8).

An occurrence is one moment when a dose is due. Occurrences are never stored: they are
computed here from a record's schedule versions whenever they are needed, and only the
patient's answer to one is stored (medication_adherence_logs, keyed by its UTC time).

How one version produces occurrences:
1. Each local date from start_date to end_date (inclusive) whose ISO weekday is in
   days_of_week, combined with each local time, in the version's time zone.
2. The local time is turned into a UTC instant. Daylight saving (rule 8):
   - a time that does not exist that day (clocks jump forward) moves forward by the size
     of the jump: 00:30 becomes 01:30 when 00:00 jumps to 01:00;
   - a time that happens twice (clocks go back) counts once, the first time.
   Python's zoneinfo does exactly this for fold=0 (the default), so no special code is
   needed; tests/test_occurrences.py checks it on Cairo's real change dates.
3. Only instants inside the version's interval [effective_from, effective_to) are kept,
   so a new version takes over exactly where the previous one ended (rule 5) and nothing
   exists before the record was entered (rule 1).
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from app.modules.scheduling.schemas import Schedule


class VersionLike(Protocol):
    """What generate_occurrences() needs from a schedule version (a ScheduleVersion row
    or any object with these attributes)."""

    version: int
    schedule: dict[str, Any]
    timezone: str
    effective_from: datetime
    effective_to: datetime | None


@dataclass(frozen=True, order=True)
class Occurrence:
    scheduled_at: datetime  # UTC
    schedule_version: int


def _dates(first: date, last: date) -> Iterator[date]:
    day = first
    while day <= last:
        yield day
        day += timedelta(days=1)


def _for_version(version: VersionLike, start: datetime, end: datetime) -> Iterator[Occurrence]:
    schedule = Schedule.model_validate(version.schedule)
    if schedule.kind != "fixed_times":
        return  # as_needed: no occurrences (SRS 6.5)

    lower = max(start, version.effective_from)
    upper = end if version.effective_to is None else min(end, version.effective_to)
    if lower >= upper:
        return

    zone = ZoneInfo(version.timezone)
    # Local dates that can hold an instant in [lower, upper); one extra day on each side
    # covers zones far from UTC and the daylight-saving shift.
    first = max(schedule.start_date, lower.astimezone(zone).date() - timedelta(days=1))
    last = upper.astimezone(zone).date() + timedelta(days=1)
    if schedule.end_date is not None:
        last = min(last, schedule.end_date)

    days = set(schedule.days_of_week)
    times = schedule.local_times()
    for day in _dates(first, last):
        if day.isoweekday() not in days:
            continue
        for local in times:
            instant = datetime.combine(day, local, tzinfo=zone).astimezone(UTC)
            if lower <= instant < upper:
                yield Occurrence(instant, version.version)


def generate_occurrences(
    versions: Iterable[VersionLike], start: datetime, end: datetime
) -> list[Occurrence]:
    """All occurrences of one record in [start, end), in time order, as UTC instants.

    `start` and `end` must be timezone-aware. If two local times land on the same instant
    (00:30 and 01:30 on a day when 00:00 jumps to 01:00), the occurrence is listed once,
    because one instant can hold only one answer.
    """
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("start and end must be timezone-aware")
    seen: dict[datetime, Occurrence] = {}
    for version in versions:
        for occurrence in _for_version(version, start, end):
            seen.setdefault(occurrence.scheduled_at, occurrence)
    return sorted(seen.values())


def find_occurrence(versions: Iterable[VersionLike], instant: datetime) -> Occurrence | None:
    """The occurrence at exactly `instant`, or None if the schedule has none there."""
    found = generate_occurrences(versions, instant, instant + timedelta(microseconds=1))
    return found[0] if found else None
