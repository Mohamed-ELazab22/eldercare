"""Features, label and scoring of the adherence follow-up suggestion (ADR-040).

The same functions run in the offline training, so these tests pin the definitions in the
M14 milestone record."""

from datetime import date, datetime, timedelta

import pytest

from app.modules.adherence_risk import features as F

# A Sunday, so the 7 days before it run Sunday to Saturday.
END = date(2026, 3, 1)


def dose(days_before: int, status: str, hour: int = 8, source: str = "a", delay=0.5):
    day = END - timedelta(days=days_before)
    return F.Dose(
        datetime(day.year, day.month, day.day, hour),
        status,
        delay if status in ("taken", "skipped") else None,
        source,
    )


def week(statuses: list[str], first_day_before: int = 7, **kw) -> list[F.Dose]:
    """One dose per day, starting `first_day_before` days before END."""
    return [dose(first_day_before - i, s, **kw) for i, s in enumerate(statuses)]


def test_not_recorded_never_counts_as_skipped():
    doses = week(["taken"] * 5 + ["not_recorded"] * 2)
    result = F.compute(doses, END)
    assert result["taken_7d"] == 1.0
    assert result["skipped_7d"] == 0
    assert result["answer_rate_7d"] == pytest.approx(5 / 7)


def test_fewer_than_five_answers_is_not_enough_data():
    result = F.compute(week(["taken"] * 4 + ["not_recorded"] * 3), END)
    assert result == F.NotEnoughData(answered=4, total=7)


def test_mostly_unanswered_week_is_not_enough_data_even_with_five_answers():
    # 5 answered of 14: fewer than half answered.
    doses = week(["taken"] * 5 + ["not_recorded"] * 2) + week(["not_recorded"] * 7, hour=20)
    result = F.compute(doses, END)
    assert result == F.NotEnoughData(answered=5, total=14)


def test_due_doses_and_doses_outside_the_window_are_ignored():
    doses = week(["taken"] * 7) + [dose(0, "skipped"), dose(-1, "skipped"), dose(3, "due")]
    result = F.compute(doses, END)
    assert result["taken_7d"] == 1.0 and result["doses_per_day_7d"] == 1.0


def test_week_month_trend_and_counts():
    month = week(["taken"] * 7, first_day_before=28) + week(["taken"] * 7, first_day_before=14)
    month += week(["taken"] * 7, first_day_before=21)
    doses = month + week(["taken"] * 4 + ["skipped"] * 3, source="b")
    result = F.compute(doses, END)
    assert result["taken_7d"] == pytest.approx(4 / 7)
    assert result["taken_28d"] == pytest.approx(25 / 28)
    assert result["trend"] == pytest.approx(4 / 7 - 25 / 28)
    assert result["skipped_7d"] == 3
    assert result["medicines_7d"] == 1  # only "b" had doses in the last 7 days


def test_evening_and_egyptian_weekend_skip_shares():
    # END - 2 is Friday 27 Feb, END - 1 is Saturday 28 Feb.
    assert (END - timedelta(days=2)).weekday() == 4
    morning = week(["taken"] * 7)
    evening = week(["skipped", "taken", "taken", "taken", "taken", "taken", "skipped"], hour=20)
    result = F.compute(morning + evening, END)
    assert result["evening_skip_28d"] == pytest.approx(2 / 7)
    # Weekend doses: Friday and Saturday, morning and evening: 1 of 4 skipped (Saturday evening).
    assert result["weekend_skip_28d"] == pytest.approx(1 / 4)


def test_median_delay_of_answered_doses():
    doses = [dose(7 - i, "taken", delay=d) for i, d in enumerate([0.1, 0.2, 3.0, 5.0, 9.0])]
    assert F.compute(doses, END)["delay_hours_7d"] == 3.0


def test_label_looks_at_the_next_seven_days_only():
    past = week(["skipped"] * 7)
    nxt = [dose(-i, "taken") for i in range(7)]  # END … END + 6
    assert F.label(past + nxt, END) == 0
    low = [dose(-i, s) for i, s in enumerate(["taken"] * 4 + ["skipped"] * 3)]
    assert F.label(low, END) == 1  # 4 of 7 taken is under 70%


def test_label_is_none_when_next_week_has_too_few_answers():
    few = [dose(-i, "not_recorded" if i > 3 else "skipped") for i in range(7)]
    assert F.label(few, END) is None


def test_exactly_seventy_percent_is_not_low():
    # 7 taken and 3 skipped in the next week: exactly 70% taken.
    doses = [dose(-i, "taken") for i in range(7)] + [dose(-i, "skipped", hour=20) for i in range(3)]
    assert F.label(doses, END) == 0


def test_baseline_rule():
    assert F.baseline_flag({"taken_7d": 0.69})
    assert not F.baseline_flag({"taken_7d": 0.70})


def test_score_returns_probability_and_only_positive_reasons():
    model = {
        "features": ["a", "b", "c", "d", "e"],
        "mean": [0.0] * 5,
        "scale": [1.0] * 5,
        "coef": [1.0, -1.0, 2.0, 0.5, 3.0],
        "intercept": 0.0,
    }
    result = F.score({"a": 1.0, "b": 1.0, "c": 1.0, "d": 1.0, "e": -1.0}, model)
    # Contributions: a 1, b -1, c 2, d 0.5, e -3 → total -0.5.
    assert result.probability == pytest.approx(1 / (1 + 2.718281828459045**0.5))
    assert [name for name, _ in result.reasons] == ["c", "a", "d"]
