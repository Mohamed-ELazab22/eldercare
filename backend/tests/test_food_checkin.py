"""Food check-in (M11, ADR-037). Synthetic ingredients and food rows only (no DDInter data).

What is checked:
- the patient saves one answer a day and sees nothing but "saved" and, for a Major only,
  which chips get the calm line (no medicine, no level, no "interaction");
- the doctor (medications scope) gets a plain diary of every food and, separately, only
  the DDInter rows between logged foods and the shared medicines active on those days;
- nothing is ever called safe: "no interaction" rows are never shown, and medicines
  without DDInter food data are listed once as not checked.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core.scopes import Scope
from app.modules.food.chips import daily_chips
from app.modules.food.models import FoodCheckin, FoodCheckinItem
from app.modules.medications.common import patient_today
from app.modules.safety.importing import name_key
from app.modules.safety.models import Ingredient, InteractionPair, InteractionSubject
from tests.conftest import audit_events, auth_header
from tests.test_duplication_findings import schedule

VERSION = "DDInter 2.0 pages, synthetic"
CHECKIN = "/api/v1/me/food-checkin"
SETTINGS = "/api/v1/me/food-settings"


def subject(db, name):
    found = db.scalar(
        select(InteractionSubject).where(
            InteractionSubject.subject_type == "food", InteractionSubject.name_key == name_key(name)
        )
    )
    if found is None:
        found = InteractionSubject(subject_type="food", name=name, name_key=name_key(name))
        db.add(found)
        db.flush()
    return found


def food_row(db, ingredient, food, severity, management="Synthetic management text."):
    db.add(
        InteractionPair(
            kind="drug_food",
            ingredient_a_id=ingredient.id,
            subject_b_id=subject(db, food).id,
            severity=severity,
            source_severity_raw=severity.capitalize(),
            source="ddinter",
            source_channel="pages",
            source_version=VERSION,
            details={"mechanism": "Synthetic", "management": management},
        )
    )


@pytest.fixture
def food(synthetic_catalog, db_session):
    """Cardiolol and Betacoag have a synthetic drug page; Cardiomab has none.
    Cardiolol: grapefruit Major, alcohol Major, potassium "no interaction".
    Betacoag: vitamin K Moderate, alcohol Moderate."""
    ing = synthetic_catalog.ingredient
    db_session.execute(
        update(Ingredient)
        .where(Ingredient.id.in_([ing["Cardiolol"].id, ing["Betacoag"].id]))
        .values(ddinter_pages_version=VERSION)
    )
    food_row(db_session, ing["Cardiolol"], "grapefruit juice", "major")
    food_row(db_session, ing["Cardiolol"], "alcohol", "major")
    food_row(db_session, ing["Cardiolol"], "Food High in Potassium", "no_interaction")
    food_row(db_session, ing["Betacoag"], "food high in vitamin K", "moderate", "Keep it steady.")
    food_row(db_session, ing["Betacoag"], "alcohol", "moderate")
    db_session.flush()
    return synthetic_catalog


def prescribe(care, cat, name, who=None):
    response = care.prescribe(
        who or care.doctor,
        {"catalog_product_id": str(cat.generic[name].id), "dosage": "1", "schedule": schedule()},
    )
    assert response.status_code == 201, response.text
    return response.json()


def reminder(care, cat, name, shared):
    body = {"medication_name": name, "schedule": schedule(), "shared_with_doctors": shared}
    if cat is not None:
        body["catalog_product_id"] = str(cat.generic[name].id)
    response = care.call(care.patient, "POST", "/api/v1/personal-reminders", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def save(care, **body):
    return care.call(care.patient, "PUT", CHECKIN, json=body)


def log(care, who=None, days=7):
    response = care.call(who or care.doctor, "GET", f"/food-log?days={days}")
    assert response.status_code == 200, response.text
    return response.json()


def pairs(food_log):
    return sorted(
        (i["food_key"], i["medicine"]["name"], i["severity"]) for i in food_log["interactions"]
    )


# --- chips ------------------------------------------------------------------------------


def test_the_daily_chips_are_the_approved_list_without_alcohol(care):
    response = care.call(care.patient, "GET", "/api/v1/food/chips")
    assert response.status_code == 200
    chips = {c["key"]: c for c in response.json()["chips"]}
    assert list(chips) == [
        "grapefruit", "potassium", "leafy_greens", "fibre", "soy",
        "salty", "sweets", "tea", "coffee", "other",
    ]  # fmt: skip
    assert "alcohol" not in chips  # a one-time settings question, never a daily chip
    assert {k for k, c in chips.items() if c["kind"] == "diary"} == {
        "salty", "sweets", "tea", "coffee"
    }  # fmt: skip
    assert chips["leafy_greens"]["examples_ar"].startswith("ملوخية")
    assert all(c["label_ar"] and c["label_en"] for c in chips.values())


def test_no_chip_for_the_ddinter_items_grain_and_food():
    items = {item for chip in daily_chips() for item in chip.food_items}
    assert "grain" not in items and "food" not in items


# --- the patient ------------------------------------------------------------------------


def test_none_of_these_is_an_answer(care, food):
    response = save(care, none_of_these=True)
    assert response.status_code == 200, response.text
    assert response.json()["notice_chip_keys"] == []
    today = care.call(care.patient, "GET", CHECKIN).json()
    assert today["checkin"]["none_of_these"] is True
    assert today["alcohol_asked"] is False


@pytest.mark.parametrize(
    "body",
    [
        {},  # neither
        {"chip_keys": ["tea"], "none_of_these": True},  # both
        {"chip_keys": ["tea", "tea"]},
        {"chip_keys": ["alcohol"]},  # not a daily chip
        {"chip_keys": ["grain"]},
        {"chip_keys": ["tea"], "other_text": "x"},  # text only with "Something else"
        {"chip_keys": ["other"], "other_text": "x" * 101},
    ],
)
def test_invalid_answers_are_refused(care, body):
    assert save(care, **body).status_code == 422


def test_a_major_gives_the_calm_line_and_nothing_about_the_medicine(care, food):
    prescribe(care, food, "Cardiolol")
    response = save(care, chip_keys=["grapefruit", "tea"])
    assert response.status_code == 200, response.text
    assert response.json()["notice_chip_keys"] == ["grapefruit"]
    text = response.text.lower()
    for word in ("cardiolol", "major", "severity", "interaction", "safe", "ddinter"):
        assert word not in text


def test_a_moderate_gives_no_line(care, food):
    prescribe(care, food, "Betacoag")  # vitamin K, as warfarin: never a line, never "stop"
    response = save(care, chip_keys=["leafy_greens"])
    assert response.json()["notice_chip_keys"] == []


def test_no_data_and_no_interaction_give_no_line(care, food):
    prescribe(care, food, "Cardiolol")
    prescribe(care, food, "Cardiomab")  # no drug page: no food data
    response = save(care, chip_keys=["potassium", "soy", "salty"])
    assert response.json()["notice_chip_keys"] == []


def test_the_calm_line_counts_the_patients_own_unshared_linked_reminder(care, food):
    reminder(care, food, "Cardiolol", shared=False)
    assert save(care, chip_keys=["grapefruit"]).json()["notice_chip_keys"] == ["grapefruit"]
    # ... but the doctor never sees what the patient did not share.
    assert log(care)["interactions"] == []


def test_saving_again_replaces_todays_answer(care, food, db_session):
    save(care, chip_keys=["tea", "other"], other_text="  koshari ")
    response = save(care, chip_keys=["coffee"])
    checkin = response.json()["checkin"]
    assert (checkin["chip_keys"], checkin["other_text"]) == (["coffee"], None)
    row = db_session.scalar(
        select(FoodCheckin).where(FoodCheckin.patient_id == care.patient.user.id)
    )
    assert row.version == 2
    [event] = audit_events(db_session, resource_id=row.id, action="food_checkin.saved")[-1:]
    assert event.details == {"version": "2"}  # no chips, no text in the audit log


# --- the doctor -------------------------------------------------------------------------


def test_the_diary_shows_every_food_plainly_and_not_recorded_days(care, food):
    save(care, chip_keys=["tea", "salty", "other"], other_text="feteer")
    body = log(care)
    assert len(body["diary"]) == 7
    today, *earlier = body["diary"]
    assert today["status"] == "answered"
    assert [i["key"] for i in today["items"]] == ["salty", "tea", "other"]
    assert today["items"][2]["other_text"] == "feteer"
    assert {d["status"] for d in earlier} == {"not_recorded"}
    assert body["interactions"] == []  # diary foods are never checked, never a warning


def test_known_interactions_list_only_ddinter_rows_with_shared_medicines(care, food):
    prescribe(care, food, "Cardiolol")
    prescribe(care, food, "Betacoag", who=care.other_doctor)
    save(care, chip_keys=["grapefruit", "leafy_greens", "potassium", "tea"])
    body = log(care)
    assert pairs(body) == [
        ("grapefruit", "Cardiolol", "major"),
        ("leafy_greens", "Betacoag", "moderate"),
    ]  # potassium: the source's "no interaction" is never shown; tea: diary only
    major = body["interactions"][0]
    assert (major["source"], major["source_version"]) == ("DDInter", VERSION)
    assert major["ingredient"] == "Cardiolol"
    assert major["ddinter_food_item"] == "grapefruit juice"
    assert major["management"] == "Synthetic management text."
    assert major["dates"] == [body["end"]]
    assert body["medicines_without_food_data"] == []


def test_medicines_without_food_data_are_listed_once(care, food):
    prescribe(care, food, "Cardiomab")  # no drug page
    care.prescribe(
        care.doctor, {"entered_name": "Free text pill", "dosage": "1", "schedule": schedule()}
    )
    reminder(care, None, "Herbal mix", shared=True)  # not linked to the catalog
    save(care, chip_keys=["grapefruit"])
    body = log(care)
    assert body["interactions"] == []
    names = sorted(m["name"] for m in body["medicines_without_food_data"])
    assert names == ["Cardiomab", "Free text pill", "Herbal mix"]
    herbal = next(m for m in body["medicines_without_food_data"] if m["name"] == "Herbal mix")
    assert herbal["verification"] == "patient_reported_unverified"


def test_a_food_logged_before_the_medicine_started_is_not_listed(care, food, db_session):
    prescribe(care, food, "Cardiolol")  # starts today
    day = patient_today(db_session, care.patient.user.id) - timedelta(days=3)
    checkin = FoodCheckin(patient_id=care.patient.user.id, local_date=day)
    db_session.add(checkin)
    db_session.flush()
    db_session.add(FoodCheckinItem(checkin_id=checkin.id, chip_key="grapefruit"))
    db_session.flush()
    body = log(care)
    assert body["interactions"] == []
    logged = next(d for d in body["diary"] if d["date"] == day.isoformat())
    assert [i["key"] for i in logged["items"]] == ["grapefruit"]


def test_the_log_needs_the_medications_scope_and_is_audited(
    client, create_user, create_doctor, make_relationship, db_session
):
    patient = create_user(role="patient")
    without = create_doctor()
    make_relationship(patient.user.id, without.user.id, [Scope.MEDICAL_RECORDS])
    with_scope = create_doctor()
    make_relationship(patient.user.id, with_scope.user.id, [Scope.MEDICATIONS])
    url = f"/api/v1/patients/{patient.user.id}/food-log"
    refused = client.get(url, headers=auth_header(without.access_token))
    assert refused.status_code == 403
    assert client.get(url, headers=auth_header(with_scope.access_token)).status_code == 200
    [event] = audit_events(db_session, resource_id=patient.user.id, action="record.viewed")
    assert event.details == {"section": "food_log"}


@pytest.mark.parametrize("days", [0, 31])
def test_the_log_range_is_limited(care, days):
    assert care.call(care.doctor, "GET", f"/food-log?days={days}").status_code == 422


# --- the one-time alcohol question -------------------------------------------------------


def test_the_alcohol_answer_is_optional_skippable_and_changeable(care, food):
    assert care.call(care.patient, "GET", SETTINGS).json()["alcohol"] is None
    skipped = care.call(care.patient, "PUT", SETTINGS, json={"alcohol": "prefer_not"})
    assert skipped.json()["alcohol"] == "prefer_not"
    assert care.call(care.patient, "GET", CHECKIN).json()["alcohol_asked"] is True
    changed = care.call(care.patient, "PUT", SETTINGS, json={"alcohol": "no"})
    assert changed.json()["alcohol"] == "no"
    assert care.call(care.patient, "PUT", SETTINGS, json={"alcohol": "maybe"}).status_code == 422


def test_alcohol_yes_with_a_major_gives_the_calm_line_only(care, food):
    prescribe(care, food, "Cardiolol")
    response = care.call(care.patient, "PUT", SETTINGS, json={"alcohol": "yes"})
    assert response.json()["notice"] is True
    for word in ("cardiolol", "major", "interaction", "severity"):
        assert word not in response.text.lower()
    # A daily save does not repeat the alcohol line: only chips are in the notice.
    assert save(care, chip_keys=["tea"]).json()["notice_chip_keys"] == []


def test_alcohol_with_a_moderate_only_gives_no_line(care, food):
    prescribe(care, food, "Betacoag")
    response = care.call(care.patient, "PUT", SETTINGS, json={"alcohol": "yes"})
    assert response.json()["notice"] is False


def test_the_daily_log_uses_the_stored_alcohol_answer(care, food):
    prescribe(care, food, "Cardiolol")
    prescribe(care, food, "Betacoag")
    care.call(care.patient, "PUT", SETTINGS, json={"alcohol": "yes"})
    save(care, none_of_these=True)
    body = log(care)
    assert body["alcohol"] == "yes"
    alcohol = [i for i in body["interactions"] if i["food_key"] == "alcohol"]
    assert sorted((i["medicine"]["name"], i["severity"]) for i in alcohol) == [
        ("Betacoag", "moderate"),
        ("Cardiolol", "major"),
    ]
    assert all(i["from_settings"] for i in alcohol)
    # Changing the answer updates today's day too.
    care.call(care.patient, "PUT", SETTINGS, json={"alcohol": "prefer_not"})
    assert [i for i in log(care)["interactions"] if i["food_key"] == "alcohol"] == []


def test_no_answer_on_a_day_means_no_alcohol_rows_for_that_day(care, food):
    prescribe(care, food, "Cardiolol")
    care.call(care.patient, "PUT", SETTINGS, json={"alcohol": "yes"})
    body = log(care)  # no daily answer yet: the day is Not Recorded
    assert body["diary"][0]["status"] == "not_recorded"
    assert body["interactions"] == []


def test_the_patient_and_the_physiotherapist_never_get_the_log(care, create_user):
    assert care.call(care.patient, "GET", "/food-log").status_code == 403
    physio = create_user(role="physiotherapist")
    assert care.call(physio, "GET", "/food-log").status_code == 403
