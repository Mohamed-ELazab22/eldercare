"""A medicine that is not in the catalog (M10-E, ADR-036), always with the fake adapter.

The doctor may confirm its active ingredients from the ingredient list (every ingredient
DDInter knows); the AI may only suggest names from that list. Only after confirmation is
the check run with them; a pair the data does not cover stays incomplete.

Synthetic data (tests/fixtures): Alphazol + Cardiomab is Major in the files; Cardiomab +
Cardiolol is in no file and neither has a full partner list, so it is not covered.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.adapters.llm import FakeLlm, get_llm
from app.core import clock
from app.modules.medications.models import DoctorMedication, DoctorMedicationIngredient
from app.modules.safety.importing_pages import import_ddinter_pages
from app.modules.safety.models import Ingredient, SafetyCheck
from tests.conftest import audit_events, auth_header, cairo_today
from tests.test_ddinter_pages_import import write_cache


def schedule() -> dict:
    """08:00 from the patient's today, built when the test runs (see cairo_today)."""
    return {"kind": "fixed_times", "times": ["08:00"], "start_date": cairo_today().isoformat()}


@pytest.fixture
def cat(synthetic_catalog):
    return synthetic_catalog


@pytest.fixture
def fake(app):
    adapter = FakeLlm()
    app.dependency_overrides[get_llm] = lambda: adapter
    return adapter


def ids(cat, *names) -> list[str]:
    return [str(cat.ingredient[name].id) for name in names]


def run(care, who, name, ingredient_ids=None, origin="doctor_selected"):
    body = {"entered_name": name}
    if ingredient_ids is not None:
        body |= {"ingredient_ids": ingredient_ids, "ingredients_origin": origin}
    return care.call(who, "POST", "/safety-checks", json=body)


def proceed(care, who, check) -> str:
    assert check.status_code == 201, check.text
    reason = {"reason": "Reviewed"} if check.json()["reason_required"] else {}
    decided = care.call(
        who,
        "POST",
        f"/safety-checks/{check.json()['id']}/decision",
        json={"decision": "proceeded", **reason},
    )
    assert decided.status_code == 200, decided.text
    return check.json()["id"]


def save(care, who, check_id, name, ingredient_ids=None):
    body = {"entered_name": name, "dosage": "1 tablet", "schedule": schedule()}
    if ingredient_ids is not None:
        body["ingredient_ids"] = ingredient_ids
    return care.call(who, "POST", "/medications", json={**body, "safety_check_id": check_id})


def confirmed_medication(care, who, name, ingredient_ids) -> dict:
    check_id = proceed(care, who, run(care, who, name, ingredient_ids))
    saved = save(care, who, check_id, name, ingredient_ids)
    assert saved.status_code == 201, saved.text
    return saved.json()


# --- the ingredient list ----------------------------------------------------------------


def test_search_lists_only_ingredients_the_data_source_knows(client, care, cat, db_session):
    db_session.add(Ingredient(name="Cardiofree", name_key="cardiofree"))  # no DDInter id
    db_session.flush()
    response = client.get(
        "/api/v1/catalog/ingredients?q=cardio", headers=auth_header(care.doctor.access_token)
    )
    assert response.status_code == 200, response.text
    names = [item["name"] for item in response.json()["items"]]
    assert {"Cardiolol", "Cardiomab"} <= set(names)
    assert "Cardiofree" not in names


def test_search_allows_a_small_misspelling(client, care, cat):
    response = client.get(
        "/api/v1/catalog/ingredients?q=neurodin", headers=auth_header(care.doctor.access_token)
    )
    assert [item["name"] for item in response.json()["items"]][:1] == ["Neurodine"]


# --- the AI suggestion ------------------------------------------------------------------

SUGGEST = "/api/v1/catalog/ingredient-suggestions"


def suggest(client, who, query):
    return client.post(SUGGEST, json={"query": query}, headers=auth_header(who.access_token))


def test_without_a_provider_nothing_is_suggested(client, care, cat):
    response = suggest(client, care.doctor, "Foreign Brand 10 mg")
    assert response.status_code == 200
    assert response.json() == {
        "query": "Foreign Brand 10 mg",
        "available": False,
        "label": "AI suggestion",
        "items": [],
    }


def test_the_llm_chooses_only_from_the_ingredient_list(client, care, cat, fake):
    fake.ingredients["foreign brand 10 mg"] = ["Alphazol", "Gliclazide-like invention", "Alphazol"]
    response = suggest(client, care.doctor, "Foreign Brand 10 mg")
    body = response.json()
    assert body["available"] is True and body["label"] == "AI suggestion"
    assert [item["name"] for item in body["items"]] == ["Alphazol"]  # invention dropped

    [(question, typed, offered)] = fake.calls
    assert (question, typed) == ("choose_ingredients", "Foreign Brand 10 mg")
    # Only ingredient names under short keys: no database ids, nothing about a patient.
    listed = {c.text for c in offered}
    assert listed >= {"Alphazol", "Cardiomab", "Neurodine"}
    assert all(c.key.startswith("i") for c in offered)
    assert not any(str(cat.ingredient["Alphazol"].id) in c.text for c in offered)


def test_a_failing_provider_gives_no_suggestion(client, care, cat, fake):
    fake.fail = True
    response = suggest(client, care.doctor, "Foreign Brand")
    assert response.status_code == 200
    assert response.json()["items"] == []


def test_a_medicine_whose_ingredient_is_not_listed_gets_nothing(client, care, cat, fake):
    # Like Diamicron (gliclazide, not in DDInter): the model can only answer "none".
    fake.ingredients["diamicron mr 60 mg"] = ["Gliclazide"]
    assert suggest(client, care.doctor, "Diamicron MR 60 mg").json()["items"] == []


# --- the check with confirmed ingredients -----------------------------------------------


def test_free_text_without_confirmation_stays_unchecked(care, cat):
    body = run(care, care.doctor, "Foreign Brand").json()
    assert body["status"] == "incomplete"
    assert body["proposed"] == {"kind": "free_text", "name": "Foreign Brand"}


def test_confirmed_ingredients_get_the_full_check(care, cat):
    existing = care.prescribe(
        care.other_doctor,
        {
            "catalog_product_id": str(cat.product["EG-903"].id),  # Cardiomab
            "dosage": "1 tablet",
            "schedule": schedule(),
        },
    )
    assert existing.status_code == 201, existing.text

    body = run(care, care.doctor, "Foreign Brand", ids(cat, "Alphazol"), "ai_suggestion").json()

    assert body["status"] == "findings"
    [finding] = body["findings"]
    assert (finding["proposed_ingredient"], finding["existing_ingredient"]) == (
        "Alphazol",
        "Cardiomab",
    )
    assert finding["severity"] == "major" and finding["source"] == "ddinter"
    assert body["proposed"] == {
        "kind": "confirmed_ingredients",
        "name": "Foreign Brand",
        "ingredients": ["Alphazol"],
        "ingredients_origin": "ai_suggestion",
    }


def test_two_confirmed_ingredients_without_data_are_incomplete_never_no_findings(care, cat):
    """Mohamed's case: two ingredients outside the fetched pages and outside every
    downloaded group, both confirmed by ingredient, with no data row -> incomplete with a
    `not_covered` gap, never "no findings"."""
    confirmed_medication(care, care.other_doctor, "Brand X", ids(cat, "Cardiolol"))

    body = run(care, care.doctor, "Brand Y", ids(cat, "Cardiomab")).json()

    assert body["status"] == "incomplete"
    assert body["findings"] == []
    [gap] = [g for g in body["coverage_gaps"] if g["reason"] == "not_covered"]
    assert {gap["proposed_ingredient"], gap["existing_ingredient"]} == {"Cardiomab", "Cardiolol"}
    # The compared medicine is checked by its confirmed ingredients and says who confirmed.
    [compared] = body["compared"]
    assert compared["ingredients"] == ["Cardiolol"]
    assert compared["ingredients_confirmed_by"] == "Dr. Two"
    assert compared["ingredients_confirmed_at"]


def test_a_files_row_between_confirmed_ingredients_is_a_finding(care, cat):
    confirmed_medication(care, care.other_doctor, "Brand X", ids(cat, "Cardiomab"))
    body = run(care, care.doctor, "Brand Y", ids(cat, "Alphazol")).json()
    assert body["status"] == "findings"
    assert body["findings"][0]["severity"] == "major"


def test_page_coverage_applies_to_confirmed_ingredients(care, cat, db_session, tmp_path):
    """Neurodine's page is complete: a confirmed ingredient it does not list gives "no
    findings from the data source". Unknownium is in no downloaded file but Cardiomab's
    page lists it: confirmed, it gets the page's finding, never "no findings"."""
    import_ddinter_pages(db_session, write_cache(tmp_path))
    unknownium = db_session.scalars(select(Ingredient).where(Ingredient.name == "Unknownium")).one()
    confirmed_medication(care, care.other_doctor, "Brand N", ids(cat, "Neurodine"))
    confirmed_medication(care, care.other_doctor, "Brand C", ids(cat, "Cardiomab"))

    body = run(care, care.doctor, "Brand U", [str(unknownium.id)]).json()

    assert body["status"] == "findings"
    [finding] = body["findings"]
    assert (finding["existing_ingredient"], finding["severity"]) == ("Cardiomab", "minor")
    # Unknownium + Neurodine: covered by Neurodine's page, no row -> no finding, no gap.
    assert not [g for g in body["coverage_gaps"] if g["reason"] == "not_covered"]


def test_an_ingredient_not_in_the_list_is_refused(care, cat, db_session):
    outside = Ingredient(name="Not In Source", name_key="not in source")
    db_session.add(outside)
    db_session.flush()
    response = run(care, care.doctor, "Brand Z", [str(outside.id)])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "ingredient_not_in_list"


@pytest.mark.parametrize(
    "body",
    [
        {"entered_name": "X", "ingredient_ids": ["00000000-0000-0000-0000-000000000001"]},
        {"entered_name": "X", "ingredients_origin": "doctor_selected"},
        {
            "catalog_product_id": "00000000-0000-0000-0000-000000000002",
            "ingredient_ids": ["00000000-0000-0000-0000-000000000001"],
            "ingredients_origin": "doctor_selected",
        },
        {
            "entered_name": "X",
            "ingredient_ids": ["00000000-0000-0000-0000-000000000001"] * 2,
            "ingredients_origin": "doctor_selected",
        },
    ],
)
def test_invalid_confirmations_are_refused(care, cat, body):
    assert care.call(care.doctor, "POST", "/safety-checks", json=body).status_code == 422


# --- saving: who confirmed and when -----------------------------------------------------


def test_saving_records_who_confirmed_and_when(care, cat, db_session):
    check = run(
        care, care.doctor, "Foreign Brand", ids(cat, "Alphazol", "Amberin"), "ai_suggestion"
    )
    check_id = proceed(care, care.doctor, check)

    saved = save(care, care.doctor, check_id, "Foreign Brand", ids(cat, "Amberin", "Alphazol"))

    assert saved.status_code == 201, saved.text
    body = saved.json()
    assert body["mapping_status"] == "confirmed"
    assert body["catalog_product"] is None
    confirmed = body["confirmed_ingredients"]
    assert confirmed["ingredients"] == ["Alphazol", "Amberin"]
    assert confirmed["confirmed_by"]["full_name"] == "Dr. One"
    assert confirmed["origin"] == "ai_suggestion"
    stored_check = db_session.get(SafetyCheck, check_id)
    entry = db_session.get(DoctorMedication, body["id"])
    assert entry.ingredients_confirmed_at == stored_check.created_at
    assert entry.ingredients_confirmed_by == care.doctor.user.id
    links = db_session.scalars(
        select(DoctorMedicationIngredient).where(
            DoctorMedicationIngredient.medication_id == entry.id
        )
    ).all()
    assert len(links) == 2
    [event] = audit_events(
        db_session, resource_id=entry.id, action="medication.ingredients_confirmed"
    )
    assert event.actor_id == care.doctor.user.id
    assert event.details["origin"] == "ai_suggestion"
    assert sorted(event.details["ingredient_ids"]) == sorted(ids(cat, "Alphazol", "Amberin"))
    # The confirmation stays with this medication: no catalog product was created.
    assert db_session.get(DoctorMedication, entry.id).catalog_product_id is None


@pytest.mark.parametrize("saved_ids", [None, ["Amberin"]])
def test_a_save_must_name_the_ingredients_the_check_ran_with(care, cat, saved_ids):
    check_id = proceed(care, care.doctor, run(care, care.doctor, "Brand", ids(cat, "Alphazol")))
    other = None if saved_ids is None else ids(cat, *saved_ids)
    response = save(care, care.doctor, check_id, "Brand", other)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "safety_check_stale"


def test_a_free_text_check_cannot_save_confirmed_ingredients(care, cat):
    check_id = proceed(care, care.doctor, run(care, care.doctor, "Brand"))
    response = save(care, care.doctor, check_id, "Brand", ids(cat, "Alphazol"))
    assert response.status_code == 409


def test_a_stored_check_still_shows_the_confirmed_ingredients(care, cat):
    check = run(care, care.doctor, "Brand", ids(cat, "Alphazol")).json()
    again = care.call(care.doctor, "GET", f"/safety-checks/{check['id']}").json()
    assert again["proposed"]["kind"] == "confirmed_ingredients"
    assert again["proposed"]["ingredients"] == ["Alphazol"]


def test_a_confirmed_medication_cannot_be_linked_to_a_product(care, cat):
    medication = confirmed_medication(care, care.doctor, "Brand", ids(cat, "Alphazol"))
    response = care.call(
        care.doctor,
        "POST",
        "/safety-checks",
        json={
            "catalog_product_id": str(cat.product["EG-901"].id),
            "medication_id": medication["id"],
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "medication_ingredients_confirmed"


def test_an_old_confirmation_check_expires_like_any_other(care, cat, monkeypatch):
    check_id = proceed(care, care.doctor, run(care, care.doctor, "Brand", ids(cat, "Alphazol")))
    later = clock.now() + timedelta(minutes=31)
    monkeypatch.setattr(clock, "now", lambda: later)
    assert save(care, care.doctor, check_id, "Brand", ids(cat, "Alphazol")).status_code == 409
