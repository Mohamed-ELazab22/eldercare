"""Train and evaluate the adherence follow-up model (ADR-040), once.

Steps, exactly as fixed in the M14 milestone record before training:
1. generate synthetic patients (generate.py) and compute the 10 features per patient-week;
2. split by patient: 70% train, 15% validation, 15% test (GroupShuffleSplit, seed 14);
3. fit a logistic regression on standardised features (shipped if it passes) and a small
   tree model (comparison only, never shipped);
4. choose the flag threshold on the validation patients: the model flags as many
   patient-weeks as the baseline rule ("last week under 70%");
5. on the test patients, compare recall at the baseline's number of flags, with a bootstrap
   over patients; pass only if the lower end of the 95% interval is above 0.

Writes `results.json` here and the model file the backend reads:
`backend/app/modules/adherence_risk/model.json`.

Run from this folder: `python train.py`
"""

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss
from sklearn.model_selection import GroupShuffleSplit
from sklearn.preprocessing import StandardScaler

from generate import F, load_config, rows

HERE = Path(__file__).resolve().parent
MODEL_FILE = HERE.parents[1] / "backend" / "app" / "modules" / "adherence_risk" / "model.json"
SEED = 14
BOOTSTRAPS = 2000


def build(data):
    """Feature matrix, labels and patient ids for scored, labelled patient-weeks."""
    kept = [r for r in data if isinstance(r[2], dict) and r[3] is not None]
    x = np.array([[r[2][name] for name in F.FEATURES] for r in kept], dtype=float)
    y = np.array([r[3] for r in kept], dtype=int)
    groups = np.array([r[0] for r in kept], dtype=int)
    return x, y, groups


def split(groups: np.ndarray):
    """Row indexes of train, validation and test; every patient is in exactly one."""
    rows_all = np.arange(len(groups))
    first = GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=SEED)
    train, rest = next(first.split(rows_all, groups=groups))
    second = GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=SEED)
    val_part, test_part = next(second.split(rest, groups=groups[rest]))
    return train, rest[val_part], rest[test_part]


def baseline(x: np.ndarray) -> np.ndarray:
    return x[:, F.FEATURES.index("taken_7d")] < F.LOW_TAKEN


def top_k(prob: np.ndarray, k: int) -> np.ndarray:
    """Flag the k highest probabilities; ties keep row order (stable sort)."""
    flags = np.zeros(len(prob), dtype=bool)
    flags[np.argsort(-prob, kind="stable")[:k]] = True
    return flags


def recall(flags: np.ndarray, y: np.ndarray) -> float:
    positives = y.sum()
    return float((flags & (y == 1)).sum() / positives) if positives else 0.0


def confusion(flags: np.ndarray, y: np.ndarray) -> dict:
    return {
        "true_positive": int((flags & (y == 1)).sum()),
        "false_positive": int((flags & (y == 0)).sum()),
        "false_negative": int((~flags & (y == 1)).sum()),
        "true_negative": int((~flags & (y == 0)).sum()),
    }


def summary(flags: np.ndarray, y: np.ndarray) -> dict:
    c = confusion(flags, y)
    flagged = c["true_positive"] + c["false_positive"]
    return {
        "flagged": flagged,
        "recall": recall(flags, y),
        "precision": c["true_positive"] / flagged if flagged else 0.0,
        "confusion": c,
    }


def bootstrap(prob, base, y, groups, seed=SEED, n=BOOTSTRAPS):
    """Recall difference (model − baseline) at the baseline's count, resampling patients."""
    rng = np.random.default_rng(seed)
    patients = np.unique(groups)
    by_patient = {p: np.flatnonzero(groups == p) for p in patients}
    diffs = []
    for _ in range(n):
        idx = np.concatenate([by_patient[p] for p in rng.choice(patients, len(patients))])
        yb, bb = y[idx], base[idx]
        if yb.sum() == 0:
            continue
        diffs.append(recall(top_k(prob[idx], int(bb.sum())), yb) - recall(bb, yb))
    return float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5)), len(diffs)


def main() -> None:
    cfg = load_config()
    data = rows(cfg)
    x, y, groups = build(data)
    train, val, test = split(groups)

    scaler = StandardScaler().fit(x[train])
    logreg = LogisticRegression(C=1.0, max_iter=1000).fit(scaler.transform(x[train]), y[train])
    tree = HistGradientBoostingClassifier(max_depth=3, max_iter=100, random_state=SEED)
    tree.fit(x[train], y[train])

    def p_lr(rows_):
        return logreg.predict_proba(scaler.transform(x[rows_]))[:, 1]

    k_val = int(baseline(x[val]).sum())
    threshold = float(np.sort(p_lr(val))[::-1][k_val - 1])

    # Test patients: used here once.
    yt, base_t = y[test], baseline(x[test])
    prob_t, prob_tree = p_lr(test), tree.predict_proba(x[test])[:, 1]
    k = int(base_t.sum())
    month_t = x[test][:, F.FEATURES.index("taken_28d")] < F.LOW_TAKEN
    lo, hi, used = bootstrap(prob_t, base_t, yt, groups[test])
    passed = lo > 0
    lr_flags, base_summary = top_k(prob_t, k), summary(base_t, yt)

    results = {
        "trained_on": date.today().isoformat(),
        "generator_version": cfg["version"],
        "data": {
            "patient_weeks": len(data),
            "not_enough_data_weeks": sum(not isinstance(r[2], dict) for r in data),
            "scored_without_label": sum(isinstance(r[2], dict) and r[3] is None for r in data),
            "labelled": int(len(y)),
            "label_1_share": float(y.mean()),
            "patients": {"train": int(len(np.unique(groups[train]))),
                         "validation": int(len(np.unique(groups[val]))),
                         "test": int(len(np.unique(groups[test])))},
            "rows": {"train": int(len(train)), "validation": int(len(val)), "test": int(len(test))},
            "test_label_1": int(yt.sum()),
        },
        "test": {
            "k": k,
            "baseline_last_week": {**base_summary,
                                   "pr_auc": float(average_precision_score(yt, 1 - x[test][:, 0]))},
            "logistic_regression_at_k": {**summary(lr_flags, yt),
                                         "pr_auc": float(average_precision_score(yt, prob_t)),
                                         "brier": float(brier_score_loss(yt, prob_t))},
            "tree_at_k_comparison_only": {**summary(top_k(prob_tree, k), yt),
                                          "pr_auc": float(average_precision_score(yt, prob_tree)),
                                          "brier": float(brier_score_loss(yt, prob_tree))},
            "reference_28_days": summary(month_t, yt),
            "logistic_regression_at_shipped_threshold": summary(prob_t >= threshold, yt),
        },
        "pass_rule": {
            "recall_difference": recall(lr_flags, yt) - base_summary["recall"],
            "bootstrap_95": [lo, hi],
            "bootstrap_resamples_used": used,
            "passed": passed,
        },
        "coefficients": dict(zip(F.FEATURES, map(float, logreg.coef_[0]), strict=True)),
        "intercept": float(logreg.intercept_[0]),
        "threshold": threshold,
    }
    (HERE / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    model = {
        "mode": "model" if passed else "baseline",
        "note": "Trained on synthetic data; an early-warning aid, not a validated clinical score.",
        "trained_on": results["trained_on"],
        "generator_version": cfg["version"],
        "features": list(F.FEATURES),
        "mean": list(map(float, scaler.mean_)),
        "scale": list(map(float, scaler.scale_)),
        "coef": list(map(float, logreg.coef_[0])),
        "intercept": float(logreg.intercept_[0]),
        "threshold": threshold,
        "higher": max(threshold, 0.5),
    }
    MODEL_FILE.write_text(json.dumps(model, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"test": results["test"], "pass_rule": results["pass_rule"]}, indent=2))


if __name__ == "__main__":
    sys.exit(main())
