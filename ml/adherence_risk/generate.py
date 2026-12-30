"""Synthetic dose histories for the adherence follow-up model (ADR-040).

There is no public dose-level adherence dataset with an open licence, so the patients here
are made up. Their patterns follow published findings (see README): about half stop a
once-daily blood-pressure drug within a year (Vrijens 2008), missed doses are more likely at
weekends (odds ratio 1.25, MEMRI), poor adherence in 20-30% of patients when measured
electronically, and more daily doses means lower adherence.

The model must not be able to just read the generator back. So every patient also has things
the model never sees: a hidden type, a hidden personal level, bad weeks, illness and family
events, a hidden decision to stop, and noise per week, per day and per dose. The model only
gets the 10 features computed from the resulting Taken / Skipped / Not Recorded answers.

Run `python generate.py --check` to print the share of labelled weeks with label 1 (the only
check allowed before training).
"""

import json
import math
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))

from app.modules.adherence_risk import features as F  # noqa: E402

CONFIG = HERE / "generator_config.json"


def load_config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def _uniform(rng: np.random.Generator, bounds: list[float]) -> float:
    return float(rng.uniform(bounds[0], bounds[1]))


def make_patient(rng: np.random.Generator, cfg: dict, pid: int) -> list[F.Dose]:
    """One patient's doses over cfg["weeks"] weeks. Nothing hidden is returned."""
    start = date.fromisoformat(cfg["start_date"])
    med = cfg["medicines"]
    n_meds = int(rng.choice(med["counts"], p=med["weights"]))
    per = cfg["doses_per_medicine"]
    schedule = []  # (source, hour)
    for m in range(n_meds):
        times = str(int(rng.choice(per["counts"], p=per["weights"])))
        options = cfg["dose_hours"][times]
        hours = options[int(rng.integers(len(options)))]
        schedule += [(f"p{pid}m{m}", h) for h in hours]
    daily = len(schedule)

    a = cfg["adherence"]
    names = list(cfg["archetypes"])
    weights = [cfg["archetypes"][n]["weight"] for n in names]
    kind = names[int(rng.choice(len(names), p=weights))]
    arche = cfg["archetypes"][kind]
    level = rng.normal(a["base_logit_mean"], a["base_logit_sd"])
    level -= max(0.0, rng.normal(a["complexity_per_extra_daily_dose_mean"],
                                 a["complexity_per_extra_daily_dose_sd"])) * (daily - 1)
    slope = _uniform(rng, arche["weekly_logit_slope"]) if "weekly_logit_slope" in arche else 0.0
    if kind == "recovering":
        level += _uniform(rng, arche["start_logit_offset"])
    weekend_extra = _uniform(rng, arche["weekend_logit"]) if kind == "weekend_dip" else 0.0
    evening_extra = _uniform(rng, arche["evening_logit"]) if kind == "evening_skipper" else 0.0
    week_sd = a["week_noise_sd"] + (arche.get("extra_week_noise_sd", 0.0))

    ans = cfg["answering"]
    answer_level = rng.normal(ans["base_logit_mean"], ans["base_logit_sd"])
    d = cfg["delay"]
    delay_mu = rng.normal(d["log_hours_mean"], d["log_hours_sd_between_patients"])
    if kind == "slow_decline":
        delay_mu += d["decline_extra"]

    stop = cfg["stopping"]
    ev = cfg["hidden_events"]
    stopped = False
    stop_answering = False
    illness_left = 0
    doses: list[F.Dose] = []
    for week in range(cfg["weeks"]):
        if not stopped and rng.random() < stop["weekly_hazard"]:
            stopped = True
            stop_answering = rng.random() < stop["stop_answering_share"]
        week_logit = level + slope * week + rng.normal(0, week_sd)
        answer_logit = answer_level + rng.normal(0, ans["week_noise_sd"])
        if rng.random() < ev["bad_week"]["weekly_probability"]:
            week_logit += _uniform(rng, ev["bad_week"]["logit"])
        if illness_left == 0 and rng.random() < ev["illness"]["weekly_probability"]:
            lo, hi = ev["illness"]["weeks"]
            illness_left = int(rng.integers(lo, hi + 1))
        if illness_left > 0:
            week_logit += _uniform(rng, ev["illness"]["logit"])
            answer_logit += ev["illness"]["answer_logit"]
            illness_left -= 1
        family = rng.random() < ev["family_event"]["weekly_probability"]
        family_weekend = _uniform(rng, ev["family_event"]["weekend_logit"]) if family else 0.0
        if stopped:
            week_logit = stop["stopped_logit"]
            if stop_answering:
                answer_logit = stop["stopped_answer_logit"]
        for day_index in range(7):
            day = start + timedelta(days=week * 7 + day_index)
            weekend = day.weekday() in F.WEEKEND
            day_logit = week_logit + rng.normal(0, a["day_noise_sd"])
            if weekend:
                day_logit += a["weekend_logit_all"] + weekend_extra + family_weekend
            elif family:
                day_logit += ev["family_event"]["other_days_logit"]
            for source, hour in schedule:
                minute = int(rng.integers(-cfg["dose_jitter_minutes"], cfg["dose_jitter_minutes"] + 1))
                when = datetime(day.year, day.month, day.day, hour) + timedelta(minutes=minute)
                logit = day_logit + (evening_extra if hour >= F.EVENING_HOUR else 0.0)
                linked = answer_logit + ans["link_to_adherence"] * (logit - a["base_logit_mean"])
                if rng.random() >= _sigmoid(linked):
                    doses.append(F.Dose(when, "not_recorded", None, source))
                    continue
                status = "taken" if rng.random() < _sigmoid(logit) else "skipped"
                delay = min(float(rng.lognormal(delay_mu, d["log_hours_sd_within"])), d["max_hours"])
                doses.append(F.Dose(when, status, delay, source))
    return doses


def rows(cfg: dict, patients: int | None = None):
    """(patient, week, features or NotEnoughData, label) for every week that has a full
    28-day history and a next week inside the simulation."""
    rng = np.random.default_rng(cfg["seed"])
    start = date.fromisoformat(cfg["start_date"])
    out = []
    for pid in range(patients or cfg["patients"]):
        doses = make_patient(rng, cfg, pid)
        for week in range(4, cfg["weeks"]):
            end_day = start + timedelta(days=week * 7)
            out.append((pid, week, F.compute(doses, end_day), F.label(doses, end_day)))
    return out


if __name__ == "__main__":
    if "--check" in sys.argv:
        data = rows(load_config())
        scored = [r for r in data if isinstance(r[2], dict)]
        labelled = [r for r in scored if r[3] is not None]
        positives = sum(r[3] for r in labelled)
        print(f"patient-weeks: {len(data)}; scored: {len(scored)}; "
              f"not enough data: {len(data) - len(scored)}; labelled: {len(labelled)}; "
              f"label 1: {positives} ({100 * positives / len(labelled):.1f}%)")
