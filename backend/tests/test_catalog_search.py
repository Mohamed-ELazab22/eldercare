"""Catalog search (FR-038, M5 point H): normalization, scoring, the confident flag."""

import pytest

from app.modules.safety.normalize import normalize
from tests.conftest import auth_header


@pytest.mark.parametrize(
    ("text", "words", "numbers"),
    [
        ("ماريفان ٥ مجم", ("ماريفان",), {5.0}),
        ("Co-Tareg 160/12.5", ("co", "tareg"), {160.0, 12.5}),
        ("Norvasc 5 mg tab", ("norvasc",), {5.0}),
        ("لانتوس قلم", ("لانتوس",), set()),
        ("إلتروكسين", ("التروكسين",), set()),  # hamza forms unified
        ("أَسْبوسيد", ("اسبوسيد",), set()),  # diacritics removed
        ("Natrilix SR 1.5", ("natrilix", "sr"), {1.5}),
        ("Glucophage XR 500", ("glucophage", "xr"), {500.0}),
        ("٤٠", (), {40.0}),
    ],
)
def test_normalize(text, words, numbers):
    result = normalize(text)
    assert result.words == words
    assert result.numbers == frozenset(numbers)


def search(client, session, q):
    response = client.get(
        "/api/v1/catalog/search", params={"q": q}, headers=auth_header(session.access_token)
    )
    assert response.status_code == 200, response.text
    return response.json()["items"]


@pytest.fixture
def doctor(create_doctor, synthetic_catalog):
    return create_doctor()


def test_exact_brand_name_is_a_confident_first_match(client, doctor):
    items = search(client, doctor, "Alphabrand 5 mg")
    assert items[0]["product_code"] == "EG-901"
    assert items[0]["confident"] is True
    assert items[0]["ingredients"] == ["Alphazol"]
    assert items[0]["source_reference"] == "team-verified"
    assert all(not item["confident"] for item in items[1:])


def test_arabic_brand_name_with_arabic_digits(client, doctor):
    items = search(client, doctor, "بيتابراند ١٠")
    assert items[0]["product_code"] == "EG-902"
    assert items[0]["confident"] is True


def test_a_misspelling_is_suggested_but_not_confident(client, doctor):
    items = search(client, doctor, "alfabrnd")
    assert items[0]["product_code"] == "EG-901"
    assert items[0]["confident"] is False


def test_a_strength_that_does_not_fit_is_never_confident(client, doctor):
    items = search(client, doctor, "Alphabrand 50")
    assert items[0]["product_code"] == "EG-901"
    assert items[0]["confident"] is False


def test_an_extra_word_is_never_confident(client, doctor):
    # Like "Concor Amlo" against plain Concor: a different product, not this one.
    items = search(client, doctor, "Alphabrand Plus")
    assert not any(item["confident"] for item in items)


def test_a_generic_name_finds_the_generic_entry_first_then_brands(client, doctor):
    items = search(client, doctor, "alphazol")
    assert items[0]["kind"] == "generic"
    assert items[0]["display_name"] == "Alphazol"
    assert items[0]["confident"] is True
    assert {item["product_code"] for item in items[1:3]} == {"EG-901", "EG-905"}


def test_nothing_close_gives_no_results(client, doctor):
    assert search(client, doctor, "zzzqqq") == []
    assert search(client, doctor, "500 mg") == []


def test_patients_can_search_to_link_a_reminder(client, create_user, synthetic_catalog):
    assert search(client, create_user(role="patient"), "Betabrand")[0]["product_code"] == "EG-902"


@pytest.mark.parametrize("q", ["a", "x" * 101])
def test_query_length_is_checked(client, doctor, q):
    response = client.get(
        "/api/v1/catalog/search", params={"q": q}, headers=auth_header(doctor.access_token)
    )
    assert response.status_code == 422


def test_inactive_products_are_not_found(client, doctor, db_session, synthetic_catalog):
    synthetic_catalog.product["EG-906"].is_active = False
    db_session.flush()
    from app.modules.safety import catalog

    catalog._cache["key"] = None  # an import would change the key; here we force it
    assert all(item["product_code"] != "EG-906" for item in search(client, doctor, "Neurobrand"))
