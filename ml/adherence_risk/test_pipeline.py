"""Checks on the synthetic data and the evaluation pipeline (run: `pytest -q` in this folder).

These run on a few patients only; they never train the real model or look at its results."""

import numpy as np

from generate import F, load_config, make_patient, rows
from train import bootstrap, build, recall, split, top_k


def small_config(patients=30, weeks=8):
    cfg = load_config()
    cfg.update(patients=patients, weeks=weeks)
    return cfg


def test_generator_is_repeatable_with_the_same_seed():
    cfg = small_config()
    first = make_patient(np.random.default_rng(1), cfg, 0)
    second = make_patient(np.random.default_rng(1), cfg, 0)
    assert first == second


def test_generator_gives_only_app_statuses_and_no_delay_without_an_answer():
    cfg = small_config()
    doses = make_patient(np.random.default_rng(2), cfg, 0)
    assert {d.status for d in doses} <= {"taken", "skipped", "not_recorded"}
    assert all((d.delay_hours is None) == (d.status == "not_recorded") for d in doses)
    assert all(0 <= d.delay_hours <= 24 for d in doses if d.delay_hours is not None)


def test_model_sees_only_the_ten_features():
    data = rows(small_config())
    scored = [r[2] for r in data if isinstance(r[2], dict)]
    assert scored and all(tuple(f) == F.FEATURES for f in scored)
    # Hidden generator settings are not features.
    hidden = {"archetype", "illness", "bad_week", "family_event", "stopped", "level"}
    assert hidden.isdisjoint(F.FEATURES)


def test_split_keeps_every_patient_in_one_part_only():
    data = rows(small_config(patients=60))
    _, _, groups = build(data)
    train, val, test = split(groups)
    parts = [set(groups[train]), set(groups[val]), set(groups[test])]
    assert not (parts[0] & parts[1]) and not (parts[0] & parts[2]) and not (parts[1] & parts[2])
    assert len(train) + len(val) + len(test) == len(groups)


def test_top_k_is_stable_and_flags_exactly_k():
    prob = np.array([0.2, 0.9, 0.9, 0.1])
    assert top_k(prob, 2).tolist() == [False, True, True, False]
    assert top_k(prob, 0).sum() == 0


def test_recall_and_bootstrap_interval():
    y = np.array([1, 0, 1, 0])
    assert recall(np.array([True, False, False, False]), y) == 0.5
    groups = np.array([0, 0, 1, 1])
    prob = np.array([0.9, 0.1, 0.8, 0.2])
    base = np.array([True, False, False, False])
    lo, hi, used = bootstrap(prob, base, y, groups, n=200)
    assert lo <= hi and used > 0
