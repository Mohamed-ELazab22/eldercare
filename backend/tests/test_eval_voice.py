"""The automatic checks of the voice faithfulness evaluation (app/eval_voice.py)."""

import csv

from app.eval_voice import CASES, check

BRANDS = {"Concor": ("Concor", "كونكور"), "Marevan": ("Marevan", "ماريفان")}
CASE = {
    "case_id": "X1",
    "recipient": "patient",
    "patient_name": "",
    "transcript": "اكتب له كون كور اتنين ونص مللي ولو حس بدوخة يوقفه",
    "expected_drugs": "Concor",
    "expected_numbers": "2.5~اتنين ونص",
    "precaution_keyword": "دوخ",
}


def draft(**fields):
    return {
        "goals": None,
        "patient_instructions": None,
        "rehab_instructions": None,
        "precautions": None,
        **fields,
    }


def test_a_faithful_draft_passes():
    good = draft(patient_instructions="كونكور ٢٫٥ مللي", precautions="لو حس بدوخة يوقفه")
    assert check(CASE, good, CASE["transcript"], BRANDS) == []


def test_each_error_type_is_found():
    bad = draft(patient_instructions="ماريفان مرة في اليوم لو حس بدوخة")
    problems = check(CASE, bad, CASE["transcript"], BRANDS)
    assert "omitted dosage (2.5)" in problems
    assert "wrong field (precaution not under precautions)" in problems
    assert "wrong drug (no Concor)" in problems
    assert "added content (Marevan)" in problems


def test_the_patient_name_must_not_reach_the_llm_or_the_draft():
    case = {**CASE, "patient_name": "Mona"}
    problems = check(case, draft(patient_instructions="Mona"), "Mona takes", BRANDS)
    assert "patient name sent to the LLM" in problems
    assert "patient name in the draft" in problems


def test_the_case_file_is_complete():
    rows = list(csv.DictReader(CASES.open(encoding="utf-8")))
    assert len(rows) >= 20
    assert len({r["case_id"] for r in rows}) == len(rows)
    assert {r["recipient"] for r in rows} == {"patient", "physiotherapist"}
