"""The current time, in one place.

Services that make time-dependent decisions (schedule versions, the answer window,
due versus not recorded) call clock.now() instead of datetime.now(), so tests can set
the time with monkeypatch.setattr(clock, "now", ...).
"""

from datetime import UTC, datetime


def now() -> datetime:
    return datetime.now(UTC)
