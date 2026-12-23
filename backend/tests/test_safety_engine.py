"""The check engine (FR-040, FR-042; M5 decision 3, points A-C): pure functions, no
database. Ingredient names are invented."""

import pytest

from app.modules.safety.engine import IngredientInfo, Medicine, run_check

# "A" and "B" count for a downloaded group (ATC code and full partner list agree);
# the "C"/"N" ones do not, like cardiovascular and nervous-system drugs.
ALPHA = IngredientInfo("alpha", "Alphazol", True, ("A01AA91",), ("A",))
BETA = IngredientInfo("beta", "Betacoag", True, ("B01AA91",), ("B",))
CARDIO = IngredientInfo("cardio", "Cardiomab", True, ("C01AA91",), ())
CARDIOL = IngredientInfo("cardiol", "Cardiolol", True, ("C07AA91",), ())
NEURO = IngredientInfo("neuro", "Neurodine", True, ("N02AA91",), ())
UNKNOWN_TO_SOURCE = IngredientInfo("gone", "Goneamid", False, ("A01AA92",), ())

PAIRS = {
    frozenset(("alpha", "beta")): "major",
    frozenset(("alpha", "cardio")): "unknown",
    frozenset(("cardio", "neuro")): "moderate",  # present although neither side counts
}


def severity_of(a, b):
    return PAIRS.get(frozenset((a, b)))


def med(name, *ingredients, reason="unmapped_medication"):
    return Medicine(ref={"name": name}, ingredients=ingredients, gap_reason=reason)


def check(proposed, *compared):
    return run_check(proposed, compared, severity_of, "ddinter v1", "list v1")


def test_no_compared_medicines_means_no_findings():
    result = check(med("Alphabrand", ALPHA))
    assert (result.status, result.findings, result.gaps) == ("no_findings", [], [])


def test_same_ingredient():
    result = check(med("Alphabrand", ALPHA), med("Alphagen", ALPHA))
    assert result.status == "findings"
    [finding] = result.findings
    assert finding.finding_type == "same_ingredient"
    assert (finding.severity, finding.source, finding.source_version) == (
        None,
        "catalog",
        "list v1",
    )
    assert finding.existing_medication_ref == {"name": "Alphagen"}


def test_interaction_from_the_data():
    result = check(med("Alphabrand", ALPHA), med("Betabrand", BETA))
    [finding] = result.findings
    assert (finding.finding_type, finding.severity) == ("interaction", "major")
    assert (finding.source, finding.source_version) == ("ddinter", "ddinter v1")
    assert result.has_major


def test_unknown_level_is_still_a_finding_but_not_major():
    result = check(med("Alphabrand", ALPHA), med("Cardiobrand", CARDIO))
    assert result.status == "findings"
    assert result.findings[0].severity == "unknown"
    assert not result.has_major


def test_a_pair_in_the_data_is_a_finding_even_if_neither_side_is_covered():
    result = check(med("Cardiobrand", CARDIO), med("Neurobrand", NEURO))
    assert [f.severity for f in result.findings] == ["moderate"]
    assert result.gaps == []


def test_covered_pair_without_data_is_no_findings():
    # Alphazol's full partner list is downloaded, so DDInter lists no interaction here.
    result = check(med("Alphabrand", ALPHA), med("Cardiolbrand", CARDIOL))
    assert (result.status, result.gaps) == ("no_findings", [])


def test_uncovered_pair_is_incomplete_never_no_findings():
    result = check(med("Cardiobrand", CARDIO), med("Cardiolbrand", CARDIOL))
    assert result.status == "incomplete"
    assert result.gaps == [
        {
            "reason": "not_covered",
            "existing": {"name": "Cardiolbrand"},
            "proposed_ingredient": "Cardiomab",
            "existing_ingredient": "Cardiolol",
        }
    ]


def test_findings_win_but_gaps_are_still_listed():
    # Point A: Cordarone-like case, a Major finding with one medicine, a gap with another.
    result = check(med("Alphabrand", ALPHA), med("Betabrand", BETA), med("Neurobrand", NEURO))
    assert result.status == "findings"
    assert [g["reason"] for g in result.gaps] == []  # Alphazol covers the Neurodine pair
    result = check(med("Cardiolbrand", CARDIOL), med("Alphabrand", ALPHA), med("Neurobrand", NEURO))
    assert result.status == "incomplete"  # no finding: Alphazol covers, Neurodine does not
    result = check(
        med("Cardiobrand", CARDIO), med("Alphabrand", ALPHA), med("Cardiolbrand", CARDIOL)
    )
    assert result.status == "findings"
    assert [g["reason"] for g in result.gaps] == ["not_covered"]


def test_an_atc_code_the_files_contradict_does_not_count():
    claims_b = IngredientInfo("claims", "Claimsbee", True, ("B01AA93",), ())  # no full list
    held_but_c = IngredientInfo("held", "Heldsee", True, ("C01AA93",), ("A",))
    assert not claims_b.covered_side
    assert not held_but_c.covered_side
    assert check(med("X", claims_b), med("Y", CARDIOL)).status == "incomplete"


def test_any_downloaded_code_counts_when_the_files_agree():
    two_codes = IngredientInfo("two", "Twocode", True, ("M01AE91", "R02AX91"), ("R",))
    assert two_codes.covered_side


def test_ingredient_not_in_the_source():
    result = check(med("Gonebrand", UNKNOWN_TO_SOURCE), med("Alphabrand", ALPHA))
    assert result.status == "incomplete"
    assert result.gaps[0]["reason"] == "ingredient_not_in_source"
    assert result.gaps[0]["missing"] == ["Goneamid"]


@pytest.mark.parametrize("reason", ["unmapped_medication", "unlinked_shared_reminder"])
def test_compared_medicine_without_ingredients(reason):
    result = check(med("Alphabrand", ALPHA), med("Free text", reason=reason))
    assert result.status == "incomplete"
    assert result.gaps == [
        {"reason": reason, "proposed": {"name": "Alphabrand"}, "existing": {"name": "Free text"}}
    ]


def test_proposed_free_text_is_always_incomplete():
    result = check(med("Typed name"))
    assert result.status == "incomplete"
    assert result.gaps == [{"reason": "unmapped_medication", "proposed": {"name": "Typed name"}}]
    result = check(
        med("Typed name"), med("Betabrand", BETA), med("Other", reason="unmapped_medication")
    )
    assert result.status == "incomplete"
    assert len(result.gaps) == 2  # the proposed one, and the other unmapped medicine


def test_combination_products_compare_every_ingredient():
    combo = med("Alphacard", ALPHA, CARDIOL)
    result = check(med("Betabrand", BETA), combo)
    assert [(f.proposed_ingredient, f.existing_ingredient) for f in result.findings] == [
        ("Betacoag", "Alphazol")
    ]
    # Betacoag counts for B, so Betacoag + Cardiolol is covered: no gap.
    assert result.gaps == []
    result = check(med("Cardiobrand", CARDIO), combo)
    assert [f.severity for f in result.findings] == ["unknown"]
    assert [g["existing_ingredient"] for g in result.gaps] == ["Cardiolol"]
