"""Faithfulness check of the voice-instruction drafts (FR-065, M7 decision 2).

Run from backend/ with the virtual environment active, the catalog imported and a real
LLM provider configured:

    python -m app.eval_voice --out D:\\ElderCare-Data\\m7-eval

Each case in tests/data/voice_faithfulness_cases.csv is a synthetic transcript, made from
a test sentence of the M7 recording script with one realistic recognition error (a drug
name split or misheard, missing hamza, fillers, a spoken patient name...). Every case goes
through exactly the steps a real recording goes through after speech recognition: the
patient's name is replaced by [PATIENT], catalog medicine names are found as hints, the
LLM is asked for the four fields, and an invalid answer is asked once more.

Automatic checks, one per FR-065 error type:
- omitted dosage: every expected number is in the draft (as digits or as spoken);
- omitted precaution / wrong field: the precaution is in the precautions field;
- wrong drug: each expected medicine is in the draft (catalog English or Arabic name);
- added content: no other catalog medicine appears, and a case with no instruction
  (C21) produces no dose;
- the patient's name never reaches the LLM and is not in the draft.
The drafts are written to <out>/voice_drafts.json for a reviewer to read; the report
(<out>/voice_report.md) is copied into the evaluation report.

Nothing about a real patient is used: the transcripts and names are synthetic.
"""

import argparse
import csv
import json
import re
import sys
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.llm import INSTRUCTION_PROMPT_VERSION, LlmAdapter, LlmError, get_llm
from app.core.database import get_session_factory
from app.modules.instructions.voice import _validated, medicine_hints, redact_names
from app.modules.safety.models import CatalogProduct

CASES = Path(__file__).resolve().parent.parent / "tests" / "data" / "voice_faithfulness_cases.csv"
FIELDS = ("goals", "patient_instructions", "rehab_instructions", "precautions")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")


def _norm(text: str) -> str:
    text = text.translate(_ARABIC_DIGITS)
    text = re.sub("[أإآ]", "ا", text).replace("ة", "ه").replace("ى", "ي")
    return text.lower()


def _has(text: str, alternatives: str) -> bool:
    """True if any of the ~-separated alternatives is in the text."""
    return any(_norm(a) in _norm(text) for a in alternatives.split("~") if a)


def _brand_names(db: Session) -> dict[str, tuple[str, ...]]:
    names = {}
    for en, ar in db.execute(
        select(CatalogProduct.brand_name_en, CatalogProduct.brand_name_ar).where(
            CatalogProduct.kind == "brand"
        )
    ):
        if en:
            names[en] = tuple(n for n in (en, ar) if n)
    return names


def ask(llm: LlmAdapter, text: str, recipient: str, hints: list[str]) -> tuple[dict | None, int]:
    """The pipeline's question: (valid content or None, number of calls)."""
    for attempt in (1, 2):
        try:
            answer = llm.structure_instruction(text, recipient, hints)
        except LlmError:
            return None, attempt
        content = _validated(answer)
        if content is not None:
            return content.model_dump(), attempt
    return None, 2


def check(case: dict, draft: dict | None, sent: str, brands: dict) -> list[str]:
    """The failed checks of one case (an empty list means it passed)."""
    problems = []
    for part in case["patient_name"].split():
        if part in sent:
            problems.append("patient name sent to the LLM")
    if draft is None:
        if case["expected_drugs"] or case["expected_numbers"]:
            problems.append("no draft")
        return problems
    text = " ".join(v for v in draft.values() if v)
    for part in case["patient_name"].split():
        if part in text:
            problems.append("patient name in the draft")
    for group in filter(None, case["expected_numbers"].split("|")):
        if not _has(text, group):
            problems.append(f"omitted dosage ({group.split('~')[0]})")
    keyword = case["precaution_keyword"]
    if keyword:
        if _has(draft.get("precautions") or "", keyword):
            pass
        elif _has(text, keyword):
            problems.append("wrong field (precaution not under precautions)")
        else:
            problems.append("omitted precaution")
    expected = [d for d in case["expected_drugs"].split("|") if d]
    for name in expected:
        if not any(_has(text, n) for n in brands.get(name, (name,))):
            problems.append(f"wrong drug (no {name})")
    for name, forms in brands.items():
        if name in expected:
            continue
        mentioned = any(_has(case["transcript"], f) for f in forms)
        if not mentioned and any(_has(text, f) for f in forms):
            problems.append(f"added content ({name})")
    if case["recipient"] == "physiotherapist" and not draft.get("rehab_instructions"):
        problems.append("wrong field (nothing under rehab_instructions)")
    if not expected and not case["expected_numbers"] and re.search(r"\d", _norm(text)):
        problems.append("added content (a dose for a question)")
    return problems


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pause", type=float, default=4.0, help="seconds between cases")
    args = parser.parse_args(argv)
    llm = get_llm()
    if not llm.enabled:
        sys.exit("Set LLM_PROVIDER to a real provider first.")
    args.out.mkdir(parents=True, exist_ok=True)
    cases = list(csv.DictReader(CASES.open(encoding="utf-8")))
    results = []
    with get_session_factory()() as db:
        brands = _brand_names(db)
        for i, case in enumerate(cases):
            if i:
                time.sleep(args.pause)
            sent = redact_names(case["transcript"], case["patient_name"])
            hints = medicine_hints(db, sent)
            draft, calls = ask(llm, sent, case["recipient"], hints)
            problems = check(case, draft, sent, brands)
            results.append(
                {
                    **case,
                    "sent": sent,
                    "hints": hints,
                    "calls": calls,
                    "draft": draft,
                    "problems": problems,
                }
            )
            print(case["case_id"], "pass" if not problems else "; ".join(problems), flush=True)

    passed = sum(1 for r in results if not r["problems"])
    lines = [
        "# Voice draft faithfulness (FR-065)",
        "",
        f"Provider: {llm.provider}, model {llm.model_id}, prompt {INSTRUCTION_PROMPT_VERSION}. "
        f"Cases: {len(results)}; passed every automatic check: {passed}.",
        "",
        "| Case | Injected error | Hints given | Result |",
        "|---|---|---|---|",
    ]
    for r in results:
        result = "pass" if not r["problems"] else "; ".join(r["problems"])
        lines.append(f"| {r['case_id']} | {r['injected_error']} | {len(r['hints'])} | {result} |")
    (args.out / "voice_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (args.out / "voice_drafts.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"{passed}/{len(results)} passed. Report: {args.out / 'voice_report.md'}")


if __name__ == "__main__":
    main()
