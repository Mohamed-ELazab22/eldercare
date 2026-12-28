"""Evaluate the Medication Safety Check on the imported real data (M5 decision 11, AC-05,
FR-045a/ADR-027 point F).

Run from backend/ with the virtual environment active, after both imports:

    python -m app.eval_safety --data D:\\ElderCare-Data\\m5-eval

Three parts; each prints its numbers and the report is also written as Markdown to
<data>/eval_report.md (copy the results into the M5 record):

1. Name matching on tests/data/name_matching_testset.csv (committed: typed names and
   expected product codes only). Target: at least 90% correct first suggestions and no
   confident match on a must-not-match input. With an LLM provider configured, the
   inputs without a confident match are also tried with the AI suggestion step.
2. The pair set, <data>/safety_pairs.csv: each pair is checked like a real check (the
   proposed product against one existing product). Target: 100% as expected, and no
   uncovered pair shown as "no findings".
3. The AI-warning sample, <data>/ai_warning_sample.csv (--warning-sample names another
   file in the same folder, for example the elderly-relevant second sample): only with an
   LLM provider. The
   warning may be switched on only if it detects at least 80% of the Major pairs and
   flags at most 20% of the negative pairs.

The pairs are asked in batches of at most 10, exactly as a real safety check asks about
its uncovered pairs, so a 60-pair sample costs 6 calls. A free API key still allows only
a few requests per minute, and a refused request counts as "not flagged", which would make
the model look worse than it is, so --pause waits between provider calls (default 4 s);
the pause used is written into the report. Use --pause 0 on a paid key.

Files 2 and 3 hold DDInter levels, so they stay in the local data folder and are never
committed (decision 5). Their columns:
- safety_pairs.csv: pair_id, proposed, existing, expected, note. `proposed` and
  `existing` are a product code (EG-001) or "generic:<DDInter name>". `expected` is a
  severity (major, moderate, minor, unknown), same_ingredient, not_covered,
  ingredient_not_in_source or no_findings.
- ai_warning_sample.csv: pair_id, ingredient_a, ingredient_b, label (major, moderate or
  negative).
"""

import argparse
import csv
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.llm import LlmAdapter, LlmError, get_llm
from app.core.database import get_session_factory
from app.modules.safety import catalog, suggest
from app.modules.safety import products as catalog_products
from app.modules.safety.ai_warnings import MAX_PAIRS
from app.modules.safety.checks import _pair_lookup, source_versions
from app.modules.safety.engine import Medicine, run_check
from app.modules.safety.importing import BRAND_LIST_SOURCE, DDINTER_SOURCE
from app.modules.safety.models import (
    CatalogProduct,
    CatalogProductIngredient,
    DataSource,
    Ingredient,
)

MATCHING_SET = Path(__file__).resolve().parents[1] / "tests" / "data" / "name_matching_testset.csv"
POSITIVE = ("product", "ingredient_only")  # the others (clarify, no_match) must not match
MATCHING_TARGET = 0.90
DETECTION_TARGET = 0.80
FALSE_ALARM_LIMIT = 0.20


class EvalError(Exception):
    pass


# --- 1. name matching -------------------------------------------------------------------


@dataclass
class MatchingResult:
    positives: int = 0
    correct_first: int = 0
    confident: int = 0
    must_not_match: int = 0
    confident_must_not_match: int = 0
    with_ai: int | None = None  # correct after the AI step, when it ran
    misses: list[str] = field(default_factory=list)

    @property
    def rate(self) -> float:
        return self.correct_first / self.positives if self.positives else 0.0

    @property
    def passed(self) -> bool:
        return self.rate >= MATCHING_TARGET and self.confident_must_not_match == 0


def read_matching_set(path: Path = MATCHING_SET) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _is_expected(row: dict, product: catalog.IndexedProduct) -> bool:
    if product.product_code == row["expected_product_code"]:
        return True
    # A generic name may also be answered by the generic entry for that ingredient.
    return (
        row["expected_outcome"] == "ingredient_only"
        and product.kind == "generic"
        and " + ".join(product.ingredients) == row["expected_ingredients"]
    )


def evaluate_matching(
    index: tuple[catalog.IndexedProduct, ...],
    rows: list[dict],
    llm: LlmAdapter | None = None,
    pause: float = 0.0,
) -> MatchingResult:
    result = MatchingResult(with_ai=0 if llm is not None and llm.enabled else None)
    for row in rows:
        matches = catalog.search(index, row["input"])
        first = matches[0] if matches else None
        if row["expected_outcome"] not in POSITIVE:
            result.must_not_match += 1
            if first is not None and first.confident:
                result.confident_must_not_match += 1
                result.misses.append(f"{row['test_id']} confident: {first.product.product_code}")
            continue
        result.positives += 1
        good = first is not None and _is_expected(row, first.product)
        result.correct_first += good
        result.confident += bool(good and first.confident)
        if not good:
            got = first.product.product_code if first else "nothing"
            result.misses.append(f"{row['test_id']} got {got}")
        if result.with_ai is not None:
            if first is not None and first.confident:
                result.with_ai += good
            else:
                if pause:
                    time.sleep(pause)
                chosen = suggest.suggest(index, llm, row["input"])
                result.with_ai += bool(chosen) and _is_expected(row, chosen[0])
    return result


# --- 2. the pair set --------------------------------------------------------------------


@dataclass
class PairResult:
    total: int = 0
    as_expected: int = 0
    uncovered_shown_as_no_findings: int = 0
    wrong: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.total > 0 and self.as_expected == self.total


def _product(db: Session, ref: str) -> catalog_products.ProductInfo:
    if ref.startswith("generic:"):
        query = (
            select(CatalogProduct.id)
            .join(
                CatalogProductIngredient, CatalogProductIngredient.product_id == CatalogProduct.id
            )
            .join(Ingredient, Ingredient.id == CatalogProductIngredient.ingredient_id)
            .where(CatalogProduct.kind == "generic", Ingredient.name == ref[len("generic:") :])
        )
    else:
        query = select(CatalogProduct.id).where(CatalogProduct.product_code == ref)
    product_id = db.scalar(query)
    if product_id is None:
        raise EvalError(f"Not in the catalog: {ref}")
    return catalog_products.load(db, {product_id})[product_id]


def outcome(result) -> str:
    """One word for a check of one pair: the first finding, else the first gap."""
    if result.findings:
        finding = result.findings[0]
        return finding.severity or str(finding.finding_type)
    if result.gaps:
        return result.gaps[0]["reason"]
    return "no_findings"


def evaluate_pairs(db: Session, rows: list[dict]) -> PairResult:
    versions = source_versions(db)
    result = PairResult()
    for row in rows:
        proposed = _product(db, row["proposed"])
        existing = _product(db, row["existing"])
        mine = Medicine(ref={"name": proposed.display_name}, ingredients=proposed.ingredients)
        theirs = Medicine(ref={"name": existing.display_name}, ingredients=existing.ingredients)
        lookup = _pair_lookup(db, mine, [theirs])
        check = run_check(
            mine,
            [theirs],
            lookup,
            versions[DDINTER_SOURCE],
            versions[BRAND_LIST_SOURCE],
            version_of=lookup.version,
        )
        got = outcome(check)
        result.total += 1
        if got == row["expected"]:
            result.as_expected += 1
        else:
            result.wrong.append(f"{row['pair_id']} expected {row['expected']}, got {got}")
        if row["expected"] == "not_covered" and got == "no_findings":
            result.uncovered_shown_as_no_findings += 1
    return result


# --- 3. the AI-warning sample -----------------------------------------------------------


@dataclass
class WarningResult:
    counts: dict[str, int] = field(default_factory=dict)  # label -> pairs
    flagged: dict[str, int] = field(default_factory=dict)  # label -> flagged
    errors: int = 0
    # Which pairs went wrong, so the record can say what the model misses, not only how
    # many: Major pairs it did not flag, and negatives it did flag.
    missed_major: list[str] = field(default_factory=list)
    flagged_negatives: list[str] = field(default_factory=list)

    def rate(self, label: str) -> float:
        return self.flagged.get(label, 0) / self.counts[label] if self.counts.get(label) else 0.0

    @property
    def passed(self) -> bool:
        return self.rate("major") >= DETECTION_TARGET and self.rate("negative") <= FALSE_ALARM_LIMIT


def evaluate_warnings(llm: LlmAdapter, rows: list[dict], pause: float = 0.0) -> WarningResult:
    """Asked the way a real check asks: in batches of at most MAX_PAIRS pairs per call
    (ai_warnings.warnings_for), not one call per pair."""
    result = WarningResult()
    batches = [rows[n : n + MAX_PAIRS] for n in range(0, len(rows), MAX_PAIRS)]
    for n, batch in enumerate(batches):
        if pause and n:
            time.sleep(pause)  # stay under the key's per-minute limit
        pairs = [(row["ingredient_a"], row["ingredient_b"]) for row in batch]
        try:
            answers = llm.possible_interactions(pairs)
        except LlmError:
            result.errors += len(batch)
            answers = [False] * len(batch)  # what the app would show: nothing
        for row, flagged in zip(batch, answers, strict=True):
            label = row["label"]
            result.counts[label] = result.counts.get(label, 0) + 1
            result.flagged[label] = result.flagged.get(label, 0) + bool(flagged)
            pair = f"{row['pair_id']} {row['ingredient_a']} + {row['ingredient_b']}"
            if label == "major" and not flagged:
                result.missed_major.append(pair)
            elif label == "negative" and flagged:
                result.flagged_negatives.append(pair)
    return result


# --- report -----------------------------------------------------------------------------


def _read(path: Path) -> list[dict] | None:
    if not path.is_file():
        return None
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _pct(value: float) -> str:
    return f"{value:.1%}"


def report(
    db: Session,
    data: Path,
    llm: LlmAdapter,
    pause: float = 0.0,
    warning_sample: str = "ai_warning_sample.csv",
) -> tuple[str, bool]:
    if db.scalar(select(DataSource.id).where(DataSource.name == DDINTER_SOURCE)) is None:
        raise EvalError("Import the data first: python -m app.import_ddinter, import_catalog.")
    versions = source_versions(db)
    lines = [
        "# Medication Safety Check evaluation",
        "",
        f"- DDInter: {versions[DDINTER_SOURCE]}",
        f"- Brand list: {versions[BRAND_LIST_SOURCE]}",
        f"- LLM provider: {llm.model_id if llm.enabled else 'none'}",
        *([f"- Pause between provider calls: {pause:g} s"] if llm.enabled else []),
        "",
    ]
    passed = True

    index = catalog.load_index(db)
    m = evaluate_matching(index, read_matching_set(), llm if llm.enabled else None, pause)
    passed &= m.passed
    lines += [
        "## 1. Name matching",
        "",
        f"- Correct first suggestion: {m.correct_first}/{m.positives} = {_pct(m.rate)} "
        f"(target at least {_pct(MATCHING_TARGET)})",
        f"- Confident and correct: {m.confident}/{m.positives}",
        f"- Confident on must-not-match inputs: {m.confident_must_not_match}/"
        f"{m.must_not_match} (target 0)",
        "- With the AI suggestion step: "
        + (f"{m.with_ai}/{m.positives}" if m.with_ai is not None else "not run (no provider)"),
        f"- Result: {'PASS' if m.passed else 'FAIL'}",
    ]
    lines += [f"  - {miss}" for miss in m.misses]
    lines.append("")

    pairs = _read(data / "safety_pairs.csv")
    lines += ["## 2. Pair set", ""]
    if pairs is None:
        lines.append("- Not run: safety_pairs.csv is not in the data folder.")
    else:
        p = evaluate_pairs(db, pairs)
        passed &= p.passed and p.uncovered_shown_as_no_findings == 0
        lines += [
            f"- As expected: {p.as_expected}/{p.total} (target all)",
            f"- Uncovered pairs shown as no findings: {p.uncovered_shown_as_no_findings} "
            "(target 0)",
            f"- Result: {'PASS' if p.passed else 'FAIL'}",
        ]
        lines += [f"  - {wrong}" for wrong in p.wrong]
    lines.append("")

    sample = _read(data / warning_sample)
    lines += ["## 3. AI warning (ADR-027)", "", f"- Sample: {warning_sample}"]
    if not llm.enabled:
        lines.append("- Not run: no LLM provider is configured. The warning stays off.")
    elif sample is None:
        lines.append(f"- Not run: {warning_sample} is not in the data folder.")
    else:
        w = evaluate_warnings(llm, sample, pause)
        lines += [
            f"- Major pairs flagged: {w.flagged.get('major', 0)}/{w.counts.get('major', 0)} "
            f"= {_pct(w.rate('major'))} (target at least {_pct(DETECTION_TARGET)})",
            f"- Moderate pairs flagged: {w.flagged.get('moderate', 0)}/"
            f"{w.counts.get('moderate', 0)} = {_pct(w.rate('moderate'))}",
            f"- Negative pairs flagged: {w.flagged.get('negative', 0)}/"
            f"{w.counts.get('negative', 0)} = {_pct(w.rate('negative'))} "
            f"(limit {_pct(FALSE_ALARM_LIMIT)}). A negative is a pair DDInter does not "
            "list, not a pair proven safe.",
            f"- Provider errors, for example a refused request (counted as not flagged): "
            f"{w.errors}",
            f"- May be switched on: {'YES' if w.passed else 'NO'}",
        ]
        if w.missed_major:
            lines += ["- Major pairs not flagged:"] + [f"  - {pair}" for pair in w.missed_major]
        if w.flagged_negatives:
            lines += ["- Negative pairs flagged:"] + [f"  - {pair}" for pair in w.flagged_negatives]
    lines.append("")
    return "\n".join(lines), passed


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the safety check on real data.")
    parser.add_argument("--data", type=Path, required=True, help="Local evaluation folder")
    parser.add_argument(
        "--warning-sample",
        default="ai_warning_sample.csv",
        help="File name of the AI-warning sample inside the data folder",
    )
    parser.add_argument(
        "--pause",
        type=float,
        default=4.0,
        help="Seconds between provider calls, to stay under a free key's limit (default 4)",
    )
    args = parser.parse_args()
    if not args.data.is_dir():
        sys.exit(f"Not a folder: {args.data}")
    with get_session_factory()() as db:
        try:
            text, passed = report(db, args.data, get_llm(), args.pause, args.warning_sample)
        except EvalError as error:
            sys.exit(str(error))
    out = (
        args.data
        / f"eval_report{Path(args.warning_sample).stem.replace('ai_warning_sample', '')}.md"
    )
    out.write_text(text, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    print(f"Written to {out}")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
