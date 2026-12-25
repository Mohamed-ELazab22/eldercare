"""Allergies in the Medication Safety Check (ADR-034).

Name-based only: a recorded allergen that names an ingredient of the proposed medicine
(after the catalog's normalisation and synonyms) is a Major finding; an allergen that
names no catalog ingredient is a gap to review manually, never "no allergy". Synthetic
catalog (tests/fixtures): Alphabrand (EG-901) contains Alphazol, Betabrand (EG-902)
contains Betacoag.
"""

import uuid

import pytest

from app.modules.safety import allergies
from app.modules.safety.engine import AllergyInfo, IngredientInfo, Medicine, run_check
from app.modules.safety.models import SafetyCheck
from tests.conftest import audit_events
from tests.test_safety_checks import decide, medication, product_id, run, save


@pytest.fixture
def cat(synthetic_catalog):
    return synthetic_catalog


def allergy(care, allergen: str, severity: str = "severe") -> dict:
    response = care.call(
        care.doctor,
        "POST",
        "/allergies",
        json={"allergen": allergen, "reaction": "Hives", "severity": severity},
    )
    assert response.status_code == 201, response.text
    return response.json()


def gaps(check: dict, reason: str) -> list[dict]:
    return [g for g in check["coverage_gaps"] if g["reason"] == reason]


# --- through the API --------------------------------------------------------------------


def test_an_allergy_to_an_ingredient_of_the_medicine_is_a_major_finding(care, cat):
    recorded = allergy(care, "alphazol")  # lower case, as a doctor may type it

    check = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()

    assert check["status"] == "findings"
    [finding] = check["findings"]
    assert finding["finding_type"] == "allergy"
    assert finding["source"] == "patient_record"
    assert finding["severity"] == "major"
    assert finding["proposed_ingredient"] == "Alphazol"
    assert finding["existing_ingredient"] == "alphazol"  # as written in the record
    assert finding["existing_medication"] == {
        "kind": "allergy",
        "id": recorded["id"],
        "allergen": "alphazol",
        "severity": "severe",
    }
    assert check["reason_required"] is True


def test_an_allergy_to_another_ingredient_is_no_finding(care, cat):
    allergy(care, "Betacoag")
    check = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()
    assert check["findings"] == []
    assert check["status"] == "no_findings"


def test_a_synonym_matches_through_the_catalog_synonym_list(care, cat, monkeypatch):
    # The real list maps names like aspirin to acetylsalicylic acid (unit test below);
    # the synthetic catalog has invented names, so one synonym is added for this test.
    monkeypatch.setitem(allergies.SYNONYMS, "alphazolum", "alphazol")
    allergy(care, "Alphazolum")
    check = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()
    assert [f["finding_type"] for f in check["findings"]] == ["allergy"]
    assert check["findings"][0]["existing_ingredient"] == "Alphazolum"


def test_an_allergy_that_matches_nothing_is_a_gap_never_a_finding(care, cat):
    recorded = allergy(care, "حساسية من دواء البرد")  # free text, names no ingredient

    check = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-902")).json()

    assert check["findings"] == []
    assert check["status"] == "incomplete"  # never "no_findings"
    [gap] = gaps(check, "allergy_not_matched")
    assert gap["allergy"]["id"] == recorded["id"]
    assert gap["allergy"]["allergen"] == "حساسية من دواء البرد"


def test_a_free_text_medicine_cannot_be_compared_with_allergies(care, cat):
    allergy(care, "Alphazol")
    check = run(care, care.doctor, entered_name="Some herbal mix").json()
    assert check["findings"] == []
    assert len(gaps(check, "allergy_not_checked")) == 1


def test_proceeding_with_an_allergy_needs_a_reason_and_never_blocks_saving(care, cat):
    allergy(care, "Alphazol")
    check = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()

    refused = decide(care, care.doctor, check["id"], decision="proceeded")
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "reason_required"

    accepted = decide(
        care, care.doctor, check["id"], decision="proceeded", reason="Tolerated before"
    )
    assert accepted.status_code == 200, accepted.text
    saved = save(care, care.doctor, check["id"], medication(product_id(cat, "EG-901")))
    assert saved.status_code == 201, saved.text  # FR-046: never blocked


def test_without_the_medical_records_scope_allergies_are_not_read(
    create_doctor, make_relationship, care, cat, db_session
):
    allergy(care, "Alphazol")  # recorded by a doctor who has the scope
    meds_only = create_doctor(full_name="Dr. Medications Only")
    make_relationship(care.patient.user.id, meds_only.user.id, scopes=("medications",))

    check = run(care, meds_only, catalog_product_id=product_id(cat, "EG-901")).json()

    assert check["findings"] == []  # nothing about the allergy leaks
    assert check["status"] == "incomplete"
    assert gaps(check, "allergies_not_shared") == [{"reason": "allergies_not_shared"}]
    assert "Alphazol" not in str(check["coverage_gaps"])
    assert not audit_events(db_session, actor_id=meds_only.user.id, action="record.viewed")


def test_reading_allergies_for_a_check_is_audited(care, cat, db_session):
    allergy(care, "Betacoag")
    run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901"))
    [row] = [
        r
        for r in audit_events(db_session, actor_id=care.doctor.user.id, action="record.viewed")
        if r.details.get("via") == "safety_check"
    ]
    assert row.resource_id == care.patient.user.id
    assert row.details == {"section": "allergies", "via": "safety_check"}


def test_an_allergy_recorded_after_the_check_makes_it_stale(care, cat, db_session):
    check = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()
    assert decide(care, care.doctor, check["id"], decision="proceeded").status_code == 200
    allergy(care, "Alphazol")

    saved = save(care, care.doctor, check["id"], medication(product_id(cat, "EG-901")))

    assert saved.status_code == 409
    assert saved.json()["error"]["code"] == "safety_check_stale"
    assert db_session.get(SafetyCheck, uuid.UUID(check["id"])).used_at is None


# --- matching and engine (no database) ----------------------------------------------------


def test_real_synonyms_and_normalisation_match_the_same_ingredient():
    asa = uuid.uuid4()
    index = allergies.build_index([(asa, "Acetylsalicylic acid"), (uuid.uuid4(), "Warfarin")])
    for allergen in ["Acetylsalicylic acid", "ASPIRIN", "Aspirin 100 mg", "اسبرين"]:
        assert allergies.match(allergen, index) == {asa}, allergen
    assert allergies.match("Penicillin", index) == frozenset()  # not in this catalog
    assert allergies.match("   ", index) == frozenset()


def test_name_based_only_no_cross_reactivity():
    # Recorded limitation: an allergy to penicillin says nothing about amoxicillin.
    amoxicillin = uuid.uuid4()
    index = allergies.build_index(
        [(uuid.uuid4(), "Benzylpenicillin"), (amoxicillin, "Amoxicillin")]
    )
    assert amoxicillin not in allergies.match("Penicillin", index)


def test_engine_allergy_rules():
    a = IngredientInfo(id="a", name="Alphazol", in_source=True)
    proposed = Medicine(ref={"kind": "catalog_product"}, ingredients=(a,))
    matched = AllergyInfo(
        ref={"kind": "allergy", "id": "1"}, allergen="alphazol", ingredient_ids=frozenset({"a"})
    )
    unmatched = AllergyInfo(
        ref={"kind": "allergy", "id": "2"}, allergen="?", ingredient_ids=frozenset()
    )

    result = run_check(proposed, [], lambda x, y: None, "d", "c", allergies=[matched, unmatched])
    assert [(f.finding_type, f.severity, f.source, f.source_version) for f in result.findings] == [
        ("allergy", "major", "patient_record", "c")
    ]
    assert [g["reason"] for g in result.gaps] == ["allergy_not_matched"]
    assert result.status == "findings" and result.has_major

    hidden = run_check(proposed, [], lambda x, y: None, "d", "c", allergies_available=False)
    assert hidden.gaps == [{"reason": "allergies_not_shared"}]
    assert hidden.status == "incomplete"
