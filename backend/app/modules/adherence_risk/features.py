"""Features, label and scoring for the adherence follow-up suggestion (ADR-040; SRS
FR-090–FR-094).

This file uses only the Python standard library and imports nothing from the app, so the
offline training in `ml/adherence_risk/` runs exactly this code on synthetic doses, and the
backend runs it on real ones. The definitions are fixed in the M14 milestone record.

Not Recorded is never a missed dose (BR-010): it only lowers the answer rate, and a week
with few answers is "Not enough data", never low risk (FR-092).
"""

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median

FEATURES = (
    "taken_7d",
    "taken_28d",
    "trend",
    "skipped_7d",
    "answer_rate_7d",
    "evening_skip_28d",
    "weekend_skip_28d",
    "delay_hours_7d",
    "medicines_7d",
    "doses_per_day_7d",
)
MIN_ANSWERED = 5
MIN_ANSWER_RATE = 0.5
LOW_TAKEN = 0.70
EVENING_HOUR = 17
# date.weekday(): Monday is 0. Friday and Saturday are the weekend in Egypt.
WEEKEND = (4, 5)
COUNTED = ("taken", "skipped", "not_recorded")


@dataclass(frozen=True)
class Dose:
    """One occurrence, with its time in the patient's own time zone."""

    local_time: datetime
    status: str  # taken, skipped, not_recorded; anything else ("due") is ignored
    delay_hours: float | None  # answer time minus dose time, for answered doses
    source: str  # the medication or shared reminder it belongs to


@dataclass(frozen=True)
class NotEnoughData:
    answered: int
    total: int


def _window(doses: list[Dose], end_day: date, days: int) -> list[Dose]:
    """Counted doses on the `days` local days before `end_day` (end_day itself excluded)."""
    start = end_day - timedelta(days=days)
    return [d for d in doses if d.status in COUNTED and start <= d.local_time.date() < end_day]


def _answered(window: list[Dose]) -> list[Dose]:
    return [d for d in window if d.status in ("taken", "skipped")]


def _enough(window: list[Dose]) -> bool:
    answered = len(_answered(window))
    return answered >= MIN_ANSWERED and answered >= MIN_ANSWER_RATE * len(window)


def _skip_share(answered: list[Dose]) -> float:
    """Share of these answered doses that were Skipped; 0 when there are none."""
    if not answered:
        return 0.0
    return sum(d.status == "skipped" for d in answered) / len(answered)


def compute(doses: list[Dose], end_day: date) -> dict[str, float] | NotEnoughData:
    """The 10 features at the start of `end_day`, or NotEnoughData for a week with too few
    answers (fewer than 5, or fewer than half of the doses)."""
    week = _window(doses, end_day, 7)
    if not _enough(week):
        return NotEnoughData(answered=len(_answered(week)), total=len(week))
    month_answered = _answered(_window(doses, end_day, 28))
    week_answered = _answered(week)
    taken_7d = 1 - _skip_share(week_answered)
    taken_28d = 1 - _skip_share(month_answered)
    delays = [d.delay_hours for d in week_answered if d.delay_hours is not None]
    return {
        "taken_7d": taken_7d,
        "taken_28d": taken_28d,
        "trend": taken_7d - taken_28d,
        "skipped_7d": float(sum(d.status == "skipped" for d in week_answered)),
        "answer_rate_7d": len(week_answered) / len(week),
        "evening_skip_28d": _skip_share(
            [d for d in month_answered if d.local_time.hour >= EVENING_HOUR]
        ),
        "weekend_skip_28d": _skip_share(
            [d for d in month_answered if d.local_time.weekday() in WEEKEND]
        ),
        "delay_hours_7d": median(delays) if delays else 0.0,
        "medicines_7d": float(len({d.source for d in week})),
        "doses_per_day_7d": len(week) / 7,
    }


def label(doses: list[Dose], start_day: date) -> int | None:
    """Training label for the 7 days from `start_day`: 1 when under 70% of the answered
    doses were taken. None when that week has too few answers to say."""
    week = _window(doses, start_day + timedelta(days=7), 7)
    if not _enough(week):
        return None
    return int(1 - _skip_share(_answered(week)) < LOW_TAKEN)


def baseline_flag(features: dict[str, float]) -> bool:
    """The simple rule: under 70% of last week's answered doses were taken."""
    return features["taken_7d"] < LOW_TAKEN


@dataclass(frozen=True)
class Score:
    probability: float
    # (feature, contribution) for the features that push the risk up, largest first.
    reasons: list[tuple[str, float]]


def score(features: dict[str, float], model: dict) -> Score:
    """Logistic regression from the model file: standardise, weigh, add the intercept.
    A reason is a feature whose contribution (weight × standardised value) is positive."""
    contributions = []
    total = model["intercept"]
    for name, mean, scale, weight in zip(
        model["features"], model["mean"], model["scale"], model["coef"], strict=True
    ):
        contribution = weight * (features[name] - mean) / scale
        total += contribution
        contributions.append((name, contribution))
    reasons = sorted((c for c in contributions if c[1] > 0), key=lambda c: -c[1])
    return Score(probability=1 / (1 + math.exp(-total)), reasons=reasons[:3])
