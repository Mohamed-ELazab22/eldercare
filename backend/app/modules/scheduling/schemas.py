"""The schedule object (SRS 6.5), shared by medications, personal reminders and (M6)
exercises. It is stored as JSON exactly as `Schedule.stored()` returns it.

    {"kind": "fixed_times", "times": ["08:00", "20:00"],
     "days_of_week": [1, 2, 3, 4, 5, 6, 7], "start_date": "2027-01-10", "end_date": null}

Times and dates are LOCAL to the patient's time zone; they are turned into UTC instants
only when occurrences are generated (occurrences.py).
"""

import re
from datetime import date, time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_TIMES = 6
ALL_DAYS = [1, 2, 3, 4, 5, 6, 7]  # ISO weekdays: 1 = Monday ... 7 = Sunday
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")  # 00:00 to 23:59, always two digits


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["fixed_times", "as_needed"] = Field(
        description="fixed_times has reminders and occurrences; as_needed has neither."
    )
    times: list[str] = Field(
        default_factory=list,
        description='Local times "HH:MM", 1 to 6, for fixed_times; empty for as_needed.',
        examples=[["08:00", "20:00"]],
    )
    days_of_week: list[int] = Field(
        default_factory=lambda: list(ALL_DAYS),
        description="ISO weekdays, 1 = Monday ... 7 = Sunday. All seven means every day.",
    )
    start_date: date
    end_date: date | None = None

    @field_validator("times")
    @classmethod
    def _times(cls, value: list[str]) -> list[str]:
        for item in value:
            if not _TIME.match(item):
                raise ValueError('Each time must be "HH:MM" between 00:00 and 23:59.')
        if len(set(value)) != len(value):
            raise ValueError("Each time may appear only once.")
        return sorted(value)  # "HH:MM" strings sort in time order

    @field_validator("days_of_week")
    @classmethod
    def _days(cls, value: list[int]) -> list[int]:
        if not value:
            raise ValueError("Choose at least one day of the week.")
        if any(day not in ALL_DAYS for day in value):
            raise ValueError("Days of the week are numbers from 1 (Monday) to 7 (Sunday).")
        if len(set(value)) != len(value):
            raise ValueError("Each day may appear only once.")
        return sorted(value)

    @model_validator(mode="after")
    def _consistent(self) -> "Schedule":
        if self.kind == "fixed_times" and not 1 <= len(self.times) <= MAX_TIMES:
            raise ValueError(f"A fixed-times schedule needs 1 to {MAX_TIMES} times.")
        if self.kind == "as_needed" and self.times:
            raise ValueError("An as-needed schedule has no times.")
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("The end date cannot be before the start date.")
        return self

    def local_times(self) -> list[time]:
        return [time.fromisoformat(item) for item in self.times]

    def stored(self) -> dict[str, Any]:
        """The JSON saved in the database (dates as ISO text)."""
        return self.model_dump(mode="json")
