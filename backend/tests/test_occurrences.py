"""The schedule model and generate_occurrences() (SRS 6.5; AC-04 "occurrences match the
schedule rules, including time zone"). Pure functions: no database."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from app.modules.scheduling.occurrences import find_occurrence, generate_occurrences
from app.modules.scheduling.schemas import Schedule

CAIRO = "Africa/Cairo"


@dataclass
class Version:
    """Stands in for a ScheduleVersion row."""

    schedule: dict[str, Any]
    timezone: str = CAIRO
    effective_from: datetime = datetime(2000, 1, 1, tzinfo=UTC)
    effective_to: datetime | None = None
    version: int = 1


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


def schedule(**fields) -> dict[str, Any]:
    base = {"kind": "fixed_times", "times": ["08:00", "20:00"], "start_date": "2027-01-10"}
    return Schedule.model_validate({**base, **fields}).stored()


def times(versions, start, end) -> list[datetime]:
    return [o.scheduled_at for o in generate_occurrences(versions, start, end)]


# --- the schedule model -------------------------------------------------------------


def test_schedule_is_normalised():
    value = Schedule.model_validate(
        {
            "kind": "fixed_times",
            "times": ["20:00", "08:00"],
            "days_of_week": [7, 1],
            "start_date": "2027-01-10",
        }
    )
    assert value.times == ["08:00", "20:00"]
    assert value.days_of_week == [1, 7]
    assert value.stored() == {
        "kind": "fixed_times",
        "times": ["08:00", "20:00"],
        "days_of_week": [1, 7],
        "start_date": "2027-01-10",
        "end_date": None,
    }


def test_days_default_to_every_day():
    assert schedule()["days_of_week"] == [1, 2, 3, 4, 5, 6, 7]


@pytest.mark.parametrize(
    "fields",
    [
        {"times": []},  # fixed_times needs at least one
        {"times": ["01:00", "02:00", "03:00", "04:00", "05:00", "06:00", "07:00"]},  # max 6
        {"times": ["08:00", "08:00"]},
        {"times": ["8:00"]},
        {"times": ["24:00"]},
        {"times": ["08:60"]},
        {"times": ["08:00:00"]},
        {"days_of_week": []},
        {"days_of_week": [0]},
        {"days_of_week": [8]},
        {"days_of_week": [1, 1]},
        {"end_date": "2027-01-09"},
        {"kind": "as_needed"},  # as_needed must not have times
        {"kind": "weekly"},
        {"colour": "red"},  # unknown fields are refused
    ],
)
def test_invalid_schedules_are_refused(fields):
    base = {"kind": "fixed_times", "times": ["08:00"], "start_date": "2027-01-10"}
    with pytest.raises(ValidationError):
        Schedule.model_validate({**base, **fields})


def test_as_needed_and_single_day_are_valid():
    Schedule.model_validate({"kind": "as_needed", "start_date": "2027-01-10"})
    Schedule.model_validate(
        {
            "kind": "fixed_times",
            "times": ["08:00"],
            "start_date": "2027-01-10",
            "end_date": "2027-01-10",
        }
    )


# --- generate_occurrences -----------------------------------------------------------


def test_twice_daily_in_cairo_winter_is_utc_plus_two():
    versions = [Version(schedule())]
    assert times(versions, utc(2027, 1, 10), utc(2027, 1, 12)) == [
        utc(2027, 1, 10, 6),
        utc(2027, 1, 10, 18),
        utc(2027, 1, 11, 6),
        utc(2027, 1, 11, 18),
    ]


def test_nothing_before_start_date_and_end_date_is_included():
    versions = [Version(schedule(start_date="2027-01-10", end_date="2027-01-11"))]
    assert times(versions, utc(2027, 1, 1), utc(2027, 2, 1)) == [
        utc(2027, 1, 10, 6),
        utc(2027, 1, 10, 18),
        utc(2027, 1, 11, 6),
        utc(2027, 1, 11, 18),
    ]


def test_range_is_half_open():
    versions = [Version(schedule())]
    # An occurrence exactly at `end` is not included; one exactly at `start` is.
    assert times(versions, utc(2027, 1, 10, 6), utc(2027, 1, 10, 18)) == [utc(2027, 1, 10, 6)]


def test_weekday_filter():
    # 2027-01-11 is a Monday (1), 2027-01-13 a Wednesday (3).
    versions = [Version(schedule(times=["09:00"], days_of_week=[1, 3]))]
    found = times(versions, utc(2027, 1, 10), utc(2027, 1, 17))
    assert found == [utc(2027, 1, 11, 7), utc(2027, 1, 13, 7)]
    assert {t.date().isoweekday() for t in found} == {1, 3}


def test_midnight_local_time_falls_on_the_previous_utc_day():
    versions = [Version(schedule(times=["00:00", "23:59"]))]
    assert times(versions, utc(2027, 1, 10), utc(2027, 1, 11)) == [
        utc(2027, 1, 10, 21, 59),  # 23:59 on the 10th in Cairo
        utc(2027, 1, 10, 22),  # 00:00 on the 11th in Cairo
    ]


def test_as_needed_has_no_occurrences():
    versions = [
        Version(Schedule.model_validate({"kind": "as_needed", "start_date": "2027-01-10"}).stored())
    ]
    assert times(versions, utc(2027, 1, 1), utc(2027, 3, 1)) == []


def test_other_time_zone():
    versions = [Version(schedule(times=["08:00"]), timezone="Asia/Tokyo")]
    assert times(versions, utc(2027, 1, 10), utc(2027, 1, 11)) == [utc(2027, 1, 10, 23)]


def test_nothing_before_the_version_starts():
    # Entered on the 12th at 10:00 UTC with a start date two days earlier: no occurrence
    # (and so no Not Recorded) before the record existed (SRS 6.5 rule 1).
    versions = [Version(schedule(), effective_from=utc(2027, 1, 12, 10))]
    assert times(versions, utc(2027, 1, 10), utc(2027, 1, 14)) == [
        utc(2027, 1, 12, 18),
        utc(2027, 1, 13, 6),
        utc(2027, 1, 13, 18),
    ]


def test_a_new_version_takes_over_where_the_old_one_ended():
    # 08:00/20:00 until the 11th 12:00 UTC, then 09:00 only (version 2).
    edited_at = utc(2027, 1, 11, 12)
    versions = [
        Version(schedule(), effective_to=edited_at),
        Version(schedule(times=["09:00"]), effective_from=edited_at, version=2),
    ]
    found = generate_occurrences(versions, utc(2027, 1, 10), utc(2027, 1, 13))
    assert [(o.scheduled_at, o.schedule_version) for o in found] == [
        (utc(2027, 1, 10, 6), 1),
        (utc(2027, 1, 10, 18), 1),
        (utc(2027, 1, 11, 6), 1),  # the morning dose before the edit is kept
        (utc(2027, 1, 12, 7), 2),  # 09:00 on the 11th was before the edit: not generated
    ]


def test_a_stopped_record_has_nothing_after_the_stop():
    versions = [Version(schedule(), effective_to=utc(2027, 1, 10, 12))]
    assert times(versions, utc(2027, 1, 10), utc(2027, 2, 1)) == [utc(2027, 1, 10, 6)]


def test_versions_in_different_zones():
    # The patient moves from Cairo to Tokyo: the old version keeps Cairo times.
    moved_at = utc(2027, 1, 10, 12)
    versions = [
        Version(schedule(times=["08:00"]), effective_to=moved_at),
        Version(
            schedule(times=["08:00"]), timezone="Asia/Tokyo", effective_from=moved_at, version=2
        ),
    ]
    assert times(versions, utc(2027, 1, 10), utc(2027, 1, 11)) == [
        utc(2027, 1, 10, 6),  # 08:00 Cairo
        utc(2027, 1, 10, 23),  # 08:00 on the 11th in Tokyo
    ]


# --- daylight saving (SRS 6.5 rule 8), Cairo 2027 -------------------------------------
# tzdata: on 2027-04-30 local 00:00 jumps to 01:00 (UTC+2 -> UTC+3); on 2027-10-28 local
# 24:00 goes back to 23:00 (UTC+3 -> UTC+2), so 23:00-23:59 happens twice that night.


def test_spring_forward_moves_a_missing_time_forward():
    versions = [Version(schedule(times=["00:30", "08:00"], start_date="2027-04-29"))]
    found = times(versions, utc(2027, 4, 29, 12), utc(2027, 4, 30, 12))
    # 00:30 on the 30th does not exist; it becomes 01:30 (UTC+3) = 22:30 UTC on the 29th.
    assert found == [utc(2027, 4, 29, 22, 30), utc(2027, 4, 30, 5)]


def test_spring_forward_two_times_on_the_same_instant_count_once():
    versions = [Version(schedule(times=["00:30", "01:30"], start_date="2027-04-30"))]
    found = times(versions, utc(2027, 4, 29, 12), utc(2027, 4, 30, 12))
    assert found == [utc(2027, 4, 29, 22, 30)]


def test_fall_back_counts_a_repeated_time_once_the_first_time():
    versions = [Version(schedule(times=["23:30"], start_date="2027-10-27"))]
    found = times(versions, utc(2027, 10, 27), utc(2027, 10, 30))
    assert found == [
        utc(2027, 10, 27, 20, 30),  # UTC+3
        utc(2027, 10, 28, 20, 30),  # first 23:30 of the repeated hour, still UTC+3
        utc(2027, 10, 29, 21, 30),  # UTC+2 from now on
    ]


def test_daily_count_stays_right_across_both_changes():
    versions = [Version(schedule(times=["08:00", "20:00"], start_date="2027-04-01"))]
    found = times(versions, utc(2027, 4, 1), utc(2027, 11, 1))
    days = (date(2027, 11, 1) - date(2027, 4, 1)).days
    # The last window hour (Oct 31 22:00 UTC onward) is Nov 1 local: 00:00 + 2 h = no dose.
    assert len(found) == 2 * days


# --- find_occurrence ----------------------------------------------------------------


def test_find_occurrence():
    versions = [Version(schedule())]
    assert find_occurrence(versions, utc(2027, 1, 10, 6)).schedule_version == 1
    assert find_occurrence(versions, utc(2027, 1, 10, 6, 1)) is None
    assert find_occurrence(versions, utc(2027, 1, 9, 6)) is None  # before start_date


def test_naive_datetimes_are_refused():
    with pytest.raises(ValueError):
        generate_occurrences([Version(schedule())], datetime(2027, 1, 1), utc(2027, 1, 2))


def test_long_range_count():
    versions = [Version(schedule(times=["08:00"], days_of_week=[1, 2, 3, 4, 5]))]
    start = utc(2027, 1, 11)  # a Monday
    assert len(times(versions, start, start + timedelta(weeks=4))) == 20
