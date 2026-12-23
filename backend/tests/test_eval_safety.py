"""python -m app.eval_safety (M5 decision 11). CI has no DDInter data, so:
- name matching runs the brand-name part of the committed test set against the committed
  brand list, imported over a stand-in DDInter folder made here (the brand list's
  ingredient names only, with invented pairs);
- the pair set and AI-warning parts run on the synthetic catalog and the fake adapter.
"""

import csv
from datetime import date
from pathlib import Path

import pytest

from app import eval_safety
from app.adapters.llm import FakeLlm
from app.modules.safety import catalog
from app.modules.safety.importing import import_catalog, import_ddinter

BRAND_LIST = Path(__file__).resolve().parents[1] / "data" / "egypt_brands.csv"
HEADER = ["DDInterID_A", "Drug_A", "DDInterID_B", "Drug_B", "Level"]


@pytest.fixture
def brand_catalog(db_session, tmp_path):
    """The real brand list over a stand-in DDInter import: every ingredient of the list
    paired with one invented drug (no DDInter data is used or needed)."""
    with BRAND_LIST.open(encoding="utf-8") as handle:
        names = sorted(
            {n.strip() for row in csv.DictReader(handle) for n in row["ingredients"].split("+")}
        )
    folder = tmp_path / "ddinter"
    folder.mkdir()
    for group in "ABDHLPRV":
        with (folder / f"ddinter_downloads_code_{group}.csv").open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(HEADER)
            if group == "A":
                for n, name in enumerate(names, start=1):
                    writer.writerow([f"SYN{n:03d}", name, "SYN999", "Inventedol", "Unknown"])
    import_ddinter(db_session, folder, date(2026, 12, 18))
    import_catalog(db_session, BRAND_LIST)
    return catalog.load_index(db_session)


def test_brand_name_matching_meets_the_targets(brand_catalog):
    rows = [r for r in eval_safety.read_matching_set() if r["input_type"] != "generic"]
    assert len(rows) == 67  # 61 brand inputs (15 Arabic variants) and 6 must-not-match

    result = eval_safety.evaluate_matching(brand_catalog, rows)

    assert result.positives == 61
    assert result.rate >= eval_safety.MATCHING_TARGET, result.misses
    assert result.confident_must_not_match == 0, result.misses
    assert result.passed
    assert result.with_ai is None  # no provider: the AI step is not run


def test_matching_with_the_ai_step(brand_catalog):
    rows = [r for r in eval_safety.read_matching_set() if r["test_id"] == "T25"]  # nexum 40
    llm = FakeLlm(choices={"nexum 40": ["Nexium | نيكسيوم | Esomeprazole | 40 mg"]})

    result = eval_safety.evaluate_matching(brand_catalog, rows, llm)

    assert result.with_ai == 1


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    return path


PAIRS = [
    ["P1", "EG-901", "EG-903", "major", ""],
    ["P2", "EG-904", "EG-903", "not_covered", ""],
    ["P3", "EG-905", "EG-901", "same_ingredient", ""],
    ["P4", "EG-904", "generic:Amberin", "unknown", ""],
    ["P5", "EG-901", "generic:Amberin", "no_findings", ""],
]


def test_pair_set_on_the_synthetic_catalog(db_session, synthetic_catalog):
    rows = [
        dict(zip(["pair_id", "proposed", "existing", "expected", "note"], r, strict=True))
        for r in PAIRS
    ]

    result = eval_safety.evaluate_pairs(db_session, rows)

    assert (result.as_expected, result.total, result.wrong) == (5, 5, [])
    assert result.passed


def test_pair_set_reports_a_wrong_outcome(db_session, synthetic_catalog):
    rows = [{"pair_id": "X", "proposed": "EG-904", "existing": "EG-903", "expected": "no_findings"}]

    result = eval_safety.evaluate_pairs(db_session, rows)

    assert not result.passed
    assert result.uncovered_shown_as_no_findings == 0  # expected no_findings, got a gap
    assert result.wrong == ["X expected no_findings, got not_covered"]


def test_unknown_catalog_entry_stops_the_evaluation(db_session, synthetic_catalog):
    rows = [{"pair_id": "X", "proposed": "EG-000", "existing": "EG-903", "expected": "major"}]
    with pytest.raises(eval_safety.EvalError, match="EG-000"):
        eval_safety.evaluate_pairs(db_session, rows)


def warning_rows(major_flagged: int, negatives_flagged: int):
    """10 Major and 10 negative pairs; the fake flags the first n of each."""
    rows, interactions = [], set()
    for label, flagged in (("major", major_flagged), ("negative", negatives_flagged)):
        for n in range(10):
            a, b = f"{label}a{n}", f"{label}b{n}"
            rows.append(
                {"pair_id": f"{label}{n}", "ingredient_a": a, "ingredient_b": b, "label": label}
            )
            if n < flagged:
                interactions.add(frozenset((a, b)))
    return rows, FakeLlm(interactions=interactions)


@pytest.mark.parametrize(
    ("major", "negative", "passed"),
    [(8, 2, True), (7, 0, False), (10, 3, False), (10, 0, True)],
)
def test_ai_warning_thresholds(major, negative, passed):
    rows, llm = warning_rows(major, negative)

    result = eval_safety.evaluate_warnings(llm, rows)

    assert result.rate("major") == major / 10
    assert result.rate("negative") == negative / 10
    assert result.passed is passed


def test_pairs_are_asked_in_batches_like_a_real_check():
    """20 pairs cost 2 calls (MAX_PAIRS = 10 per call), as ai_warnings asks them."""
    rows, llm = warning_rows(10, 0)

    eval_safety.evaluate_warnings(llm, rows)

    assert [name for name, *_rest in llm.calls] == ["possible_interactions"] * 2
    assert [len(pairs) for _name, pairs in llm.calls] == [10, 10]


def test_provider_errors_count_as_not_flagged():
    rows, llm = warning_rows(10, 0)
    llm.fail = True

    result = eval_safety.evaluate_warnings(llm, rows)

    assert result.errors == 20  # both batches failed: every pair counts as not flagged
    assert result.rate("major") == 0 and not result.passed


def test_report_lists_every_part(db_session, synthetic_catalog, tmp_path):
    write_csv(
        tmp_path / "safety_pairs.csv",
        ["pair_id", "proposed", "existing", "expected", "note"],
        PAIRS,
    )
    rows, llm = warning_rows(9, 1)
    write_csv(
        tmp_path / "ai_warning_sample.csv",
        ["pair_id", "ingredient_a", "ingredient_b", "label"],
        [list(r.values()) for r in rows],
    )

    text, _passed = eval_safety.report(db_session, tmp_path, llm)

    assert "- As expected: 5/5 (target all)" in text
    assert "- Major pairs flagged: 9/10 = 90.0%" in text
    assert "- May be switched on: YES" in text
    assert "A negative is a pair DDInter does not list, not a pair proven safe." in text


def test_another_warning_sample_file_can_be_named(db_session, synthetic_catalog, tmp_path):
    """--warning-sample, used for the second (elderly-relevant) sample."""
    rows, llm = warning_rows(10, 0)
    write_csv(
        tmp_path / "ai_warning_sample_relevant.csv",
        ["pair_id", "ingredient_a", "ingredient_b", "label"],
        [list(r.values()) for r in rows],
    )

    text, _passed = eval_safety.report(
        db_session, tmp_path, llm, warning_sample="ai_warning_sample_relevant.csv"
    )

    assert "- Sample: ai_warning_sample_relevant.csv" in text
    assert "- Major pairs flagged: 10/10 = 100.0%" in text


def test_report_without_the_local_files(db_session, synthetic_catalog, tmp_path):
    text, _passed = eval_safety.report(db_session, tmp_path, FakeLlm(enabled=False))

    assert "Not run: safety_pairs.csv is not in the data folder." in text
    assert "Not run: ai_warning_sample.csv is not in the data folder." not in text  # no provider
    assert "Not run: no LLM provider is configured. The warning stays off." in text
