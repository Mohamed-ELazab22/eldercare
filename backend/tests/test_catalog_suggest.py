"""AI name suggestions (FR-045, M5 point G), always with the fake adapter: no test calls a
real provider. Uses the synthetic catalog (6 brands, 7 generic entries)."""

import pytest
from pydantic import ValidationError

from app.adapters.llm import FakeLlm, get_llm
from app.core.config import Settings
from app.modules.safety.suggest import MAX_CANDIDATES, MAX_SUGGESTIONS
from tests.conftest import auth_header

URL = "/api/v1/catalog/suggest"


@pytest.fixture
def doctor(create_doctor):
    return create_doctor()


@pytest.fixture
def fake(app):
    adapter = FakeLlm()
    app.dependency_overrides[get_llm] = lambda: adapter
    return adapter


def ask(client, who, query):
    return client.post(URL, json={"query": query}, headers=auth_header(who.access_token))


def test_without_a_provider_nothing_is_suggested(client, doctor, synthetic_catalog):
    response = ask(client, doctor, "alfabrnd")

    assert response.status_code == 200
    assert response.json() == {
        "query": "alfabrnd",
        "available": False,
        "label": "AI suggestion",
        "items": [],
    }


def test_llm_chooses_only_from_the_candidates(client, doctor, synthetic_catalog, fake):
    fake.choices["حبوب القلب"] = [
        "Cardiobrand | كارديوبراند | Cardiomab | 20 mg",
        "Not in the catalog",  # comes back as an unknown key and is discarded
        "Cardiobrand | كارديوبراند | Cardiomab | 20 mg",  # duplicates are dropped
        "Amberin",
    ]

    response = ask(client, doctor, "حبوب القلب")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["available"] is True
    assert body["label"] == "AI suggestion"
    assert [item["product_code"] for item in body["items"]] == [
        "EG-903",
        synthetic_catalog.generic["Amberin"].product_code,
    ]


def test_only_names_are_sent_to_the_llm(client, doctor, synthetic_catalog, fake):
    ask(client, doctor, "حبوب القلب")

    [(question, typed, candidates)] = fake.calls
    assert question == "choose_products"
    assert typed == "حبوب القلب"
    # All 6 brands, then the 7 generic entries; short local keys, no database ids.
    assert len(candidates) == 13 <= MAX_CANDIDATES
    assert [c.key for c in candidates] == [f"c{n}" for n in range(1, 14)]
    ids = {str(p.id) for p in synthetic_catalog.product.values()}
    assert not any(i in c.text for c in candidates for i in ids)
    assert candidates[0].text == "Alphabrand | ألفابراند | Alphazol | 5 mg"


def test_confident_search_does_not_ask_the_llm(client, doctor, synthetic_catalog, fake):
    response = ask(client, doctor, "Alphabrand")

    assert response.json()["items"] == []
    assert fake.calls == []


def test_a_failing_llm_gives_no_suggestions(client, doctor, synthetic_catalog, fake):
    fake.fail = True  # a timeout or provider error

    response = ask(client, doctor, "حبوب القلب")

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["available"] is True


def test_an_invalid_llm_answer_gives_no_suggestions(client, app, doctor, synthetic_catalog):
    class Broken(FakeLlm):
        def choose_products(self, typed_name, candidates):
            return {"c1": "not a list"}

    app.dependency_overrides[get_llm] = lambda: Broken()

    assert ask(client, doctor, "حبوب القلب").json()["items"] == []


def test_at_most_five_suggestions(client, doctor, synthetic_catalog, fake):
    fake.choices["x y"] = [
        "Alphabrand | ألفابراند | Alphazol | 5 mg",
        "Betabrand | بيتابراند | Betacoag | 10 mg",
        "Cardiobrand | كارديوبراند | Cardiomab | 20 mg",
        "Cardiolbrand | كارديولبراند | Cardiolol | 40 mg",
        "Alphacard | ألفاكارد | Alphazol + Cardiolol | 5 mg/40 mg",
        "Neurobrand | نيوروبراند | Neurodine | 50 mg",
    ]

    assert len(ask(client, doctor, "x y").json()["items"]) == MAX_SUGGESTIONS


def test_suggestions_are_rate_limited_per_doctor(client, doctor, create_doctor):
    for _ in range(20):
        assert ask(client, doctor, "abc").status_code == 200

    assert ask(client, doctor, "abc").status_code == 429
    # Another doctor has a separate allowance.
    assert ask(client, create_doctor(), "abc").status_code == 200


def test_query_is_validated(client, doctor):
    assert ask(client, doctor, "a").status_code == 422
    assert ask(client, doctor, "a" * 101).status_code == 422


def test_fake_provider_is_refused_in_production(tmp_path):
    base = {
        "_env_file": None,
        "database_url": "postgresql://x",
        "jwt_secret_key": "k" * 32,
        "storage_dir": tmp_path,  # absolute on every operating system
    }
    with pytest.raises(ValidationError, match="tests only"):
        Settings(**base, environment="production", llm_provider="fake")
    assert Settings(**base, environment="test", llm_provider="fake").llm_provider == "fake"
    default = Settings(**base)
    # The warning is on by default since its 2026-12-23 evaluation, but it does nothing
    # without a provider, and "none" is the default provider.
    assert (default.llm_provider, default.ai_warning_enabled) == ("none", True)
