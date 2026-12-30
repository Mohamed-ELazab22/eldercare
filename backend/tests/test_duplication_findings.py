"""Therapeutic duplication as a finding: two different ingredients that DDInter's drug
pages place in the same drug class. Synthetic pages only (no DDInter data)."""

import pytest

from app.modules.safety.engine import IngredientInfo, Medicine, run_check
from app.modules.safety.importing_pages import import_ddinter_pages
from app.modules.safety.models import SafetyCheckFinding
from tests.conftest import cairo_today
from tests.test_ddinter_pages_import import VERSION, write_cache


def schedule() -> dict:
    """08:00 from the patient's today, built when the test runs (see cairo_today)."""
    return {"kind": "fixed_times", "times": ["08:00"], "start_date": cairo_today().isoformat()}


def ingredient(n: int, name: str) -> IngredientInfo:
    return IngredientInfo(id=n, name=name, in_source=True, full_list_from_page=True)


A, B, C = ingredient(1, "Alpha"), ingredient(2, "Beta"), ingredient(3, "Gamma")
CLASSES = {1: {"beta blockers": "pages v"}, 2: {"beta blockers": "pages v"}, 3: {}}


def check(proposed, existing, severity=None, classes=CLASSES):
    return run_check(
        Medicine(ref={"name": "new"}, ingredients=(proposed,)),
        [Medicine(ref={"name": "old"}, ingredients=(existing,))],
        lambda a, b: severity,
        "files v",
        "list v",
        classes_of=(lambda i: classes.get(i, {})) if classes is not None else None,
    )


# --- the rule ---------------------------------------------------------------------------


def test_the_same_class_is_a_duplication_finding_without_a_level():
    result = check(A, B)
    [finding] = result.findings
    assert finding.finding_type == "duplication"
    assert (finding.proposed_ingredient, finding.existing_ingredient) == ("Alpha", "Beta")
    assert finding.drug_class == "beta blockers"
    assert (finding.severity, finding.source, finding.source_version) == (
        None,
        "ddinter",
        "pages v",
    )
    assert result.status == "findings"
    assert not result.has_major  # no reason is needed for a duplication alone


def test_an_interaction_is_still_reported_next_to_the_duplication():
    result = check(A, B, severity="moderate")
    assert sorted(f.finding_type for f in result.findings) == ["duplication", "interaction"]


def test_different_classes_give_no_duplication():
    assert check(A, C).findings == []


def test_the_same_ingredient_is_reported_once_as_the_same_ingredient():
    [finding] = check(A, A).findings
    assert finding.finding_type == "same_ingredient"


def test_without_class_data_nothing_is_added():
    assert check(A, B, classes=None).findings == []


# --- through the API, with synthetic drug pages ----------------------------------------


def page(drug_class: str) -> dict:
    return {
        "drug_drug": [],
        "food": [],
        "disease": [],
        "duplication": [
            {
                "interaction_id": 1,
                "drugmulti_trade": "Combo",
                "drugmulti": "x/y",
                "drugtype": drug_class,
                "warning": "Two medicines of this class.",
                "note": "Ask.",
            }
        ],
    }


@pytest.fixture
def pages(db_session, synthetic_catalog, tmp_path):
    # Cardiomab (SYN004) and Neurodine (SYN006) in the same class; no drug-drug rows, so
    # the pair is covered by the pages and has no interaction.
    cache = write_cache(tmp_path, {"SYN004": page("anti-x agen"), "SYN006": page("anti-x agen")})
    import_ddinter_pages(db_session, cache)
    return synthetic_catalog


def test_a_check_reports_the_duplication_with_ddinters_class(care, pages, db_session):
    existing = care.prescribe(
        care.other_doctor,
        {
            "catalog_product_id": str(pages.generic["Neurodine"].id),
            "dosage": "1 tablet",
            "schedule": schedule(),
        },
    )
    assert existing.status_code == 201, existing.text

    response = care.call(
        care.doctor,
        "POST",
        "/safety-checks",
        json={"catalog_product_id": str(pages.generic["Cardiomab"].id)},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "findings"
    assert body["reason_required"] is False
    [finding] = body["findings"]
    assert finding["finding_type"] == "duplication"
    assert finding["drug_class"] == "anti-x agen"
    assert (finding["proposed_ingredient"], finding["existing_ingredient"]) == (
        "Cardiomab",
        "Neurodine",
    )
    assert finding["severity"] is None
    assert (finding["source"], finding["source_version"]) == ("ddinter", VERSION)
    stored = db_session.query(SafetyCheckFinding).filter_by(check_id=body["id"]).one()
    assert stored.drug_class == "anti-x agen"
    again = care.call(care.doctor, "GET", f"/safety-checks/{body['id']}").json()
    assert again["findings"][0]["drug_class"] == "anti-x agen"


def test_other_findings_have_no_drug_class(care, synthetic_catalog):
    care.prescribe(
        care.other_doctor,
        {
            "catalog_product_id": str(synthetic_catalog.product["EG-903"].id),
            "dosage": "1 tablet",
            "schedule": schedule(),
        },
    )
    body = care.call(
        care.doctor,
        "POST",
        "/safety-checks",
        json={"catalog_product_id": str(synthetic_catalog.product["EG-901"].id)},
    ).json()
    assert [f["drug_class"] for f in body["findings"]] == [None]
