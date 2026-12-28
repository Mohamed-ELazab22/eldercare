"""The Gemini adapter (M5 PR 3), tested without the network.

Every test answers the request from a mock transport, so no test ever reaches Google and
CI needs no key (rule 7: CI never calls external AI). What is checked here:
- the request: URL, the key header, JSON-only output, and that nothing but medicine names
  is in the body;
- the answers: a valid one is parsed, and every broken one raises LlmError, because the
  callers then show nothing from the LLM;
- the retry: once on a timeout or 503, not on a 400.
"""

import json

import httpx2 as httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.adapters.gemini import GeminiLlm
from app.adapters.llm import Candidate, LlmError
from app.core.config import Settings

KEY = "test-key-not-a-real-one"
MODEL = "gemini-3.5-flash-lite"


def reply(answer: dict, finish: str = "STOP") -> dict:
    """A Gemini answer: the model's JSON comes back as the text of one part."""
    return {
        "candidates": [
            {"content": {"parts": [{"text": json.dumps(answer)}]}, "finishReason": finish}
        ],
        "modelVersion": MODEL,
    }


def adapter(handler) -> GeminiLlm:
    return GeminiLlm(
        api_key=SecretStr(KEY),
        model=MODEL,
        timeout_seconds=1.0,
        retry_delay_seconds=0.0,  # no test waits
        transport=httpx.MockTransport(handler),
    )


def answering(body: dict, status: int = 200):
    """A provider that always sends the same answer, and records the requests."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body)

    return handler, seen


# --- possible_interactions (the AI warning, FR-045a) -------------------------------------


def test_the_request_asks_the_right_model_for_json_and_sends_only_names():
    handler, seen = answering(reply({"interacting": ["p1"]}))

    assert adapter(handler).possible_interactions([("Amiodarone", "Bisoprolol")]) == [True]

    [request] = seen
    assert request.url.path == f"/v1beta/models/{MODEL}:generateContent"
    assert request.headers["x-goog-api-key"] == KEY
    body = json.loads(request.content)
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseJsonSchema"]["required"] == ["interacting"]
    # Only the two medicine names, no patient data of any kind (rule 7).
    text = body["contents"][0]["parts"][0]["text"]
    assert "p1: Amiodarone + Bisoprolol" in text
    assert len(body["contents"]) == 1


def test_all_pairs_of_one_check_go_in_a_single_request():
    """A safety check with several uncovered pairs costs one call, not one per pair."""
    handler, seen = answering(reply({"interacting": ["p3", "p1"]}))
    pairs = [("Amiodarone", "Bisoprolol"), ("Warfarin", "Metformin"), ("Digoxin", "Verapamil")]

    assert adapter(handler).possible_interactions(pairs) == [True, False, True]

    assert len(seen) == 1
    text = json.loads(seen[0].content)["contents"][0]["parts"][0]["text"]
    assert "p2: Warfarin + Metformin" in text and "p3: Digoxin + Verapamil" in text


def test_an_empty_answer_means_nothing_is_suggested():
    handler, seen = answering(reply({"interacting": []}))

    assert adapter(handler).possible_interactions([("A", "B"), ("C", "D")]) == [False, False]
    assert len(seen) == 1


def test_an_id_that_was_not_asked_about_is_ignored():
    handler, _seen = answering(reply({"interacting": ["p9", "p1"]}))

    assert adapter(handler).possible_interactions([("A", "B")]) == [True]


def test_no_pairs_asks_nothing():
    handler, seen = answering(reply({"interacting": []}))

    assert adapter(handler).possible_interactions([]) == []
    assert seen == []


@pytest.mark.parametrize(
    "body",
    [
        {"candidates": []},  # no candidate
        {"promptFeedback": {"blockReason": "SAFETY"}},  # the prompt was blocked
        {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]},
        {"candidates": [{"content": {"parts": [{"text": '"a string"'}]}}]},
        {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]},  # field missing
        {"candidates": [{"content": {"parts": [{"text": '{"interacting": "p1"}'}]}}]},
        {"candidates": [{"content": {"parts": [{"text": '{"interacting": [1]}'}]}}]},
        reply({"interacting": ["p1"]}, finish="MAX_TOKENS"),  # answer cut off
    ],
)
def test_a_broken_answer_raises_llm_error(body):
    handler, _seen = answering(body)

    with pytest.raises(LlmError):
        adapter(handler).possible_interactions([("Amiodarone", "Bisoprolol")])


def test_a_non_json_body_raises_llm_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>gateway</html>")

    with pytest.raises(LlmError):
        adapter(handler).possible_interactions([("Amiodarone", "Bisoprolol")])


# --- choose_products (AI name suggestions, FR-045) --------------------------------------


def test_choose_products_returns_the_keys_and_offers_the_candidates():
    handler, seen = answering(reply({"keys": ["c2", "c1"]}))
    candidates = [
        Candidate(key="c1", text="Marevan | Warfarin"),
        Candidate(key="c2", text="Norvasc"),
    ]

    assert adapter(handler).choose_products("نورفاسك", candidates) == ["c2", "c1"]

    text = json.loads(seen[0].content)["contents"][0]["parts"][0]["text"]
    assert "c1: Marevan | Warfarin" in text and "c2: Norvasc" in text
    assert "نورفاسك" in text


@pytest.mark.parametrize("answer", [{"keys": "c1"}, {"keys": [1, 2]}, {"products": ["c1"]}])
def test_choose_products_rejects_an_answer_that_is_not_a_list_of_keys(answer):
    handler, _seen = answering(reply(answer))

    with pytest.raises(LlmError):
        adapter(handler).choose_products("x", [Candidate(key="c1", text="Norvasc")])


def test_an_invented_key_is_returned_but_the_caller_discards_it():
    # The adapter does not know the catalog; suggest.py keeps only offered keys.
    handler, _seen = answering(reply({"keys": ["c99"]}))

    assert adapter(handler).choose_products("x", [Candidate(key="c1", text="Norvasc")]) == ["c99"]


# --- choose_ingredients (medicine not in the catalog, ADR-036) ---------------------------


def test_choose_ingredients_sends_only_the_typed_name_and_the_list():
    handler, seen = answering(reply({"keys": ["i2"]}))
    listed = [Candidate(key="i1", text="Amlodipine"), Candidate(key="i2", text="Gliclazide")]

    assert adapter(handler).choose_ingredients("Diamicron MR 60 mg", listed) == ["i2"]

    text = json.loads(seen[0].content)["contents"][0]["parts"][0]["text"]
    assert "i1: Amlodipine" in text and "i2: Gliclazide" in text
    assert "Typed name: Diamicron MR 60 mg" in text


@pytest.mark.parametrize("answer", [{"keys": "i1"}, {"keys": [1]}, {"ingredients": ["i1"]}])
def test_choose_ingredients_rejects_an_answer_that_is_not_a_list_of_keys(answer):
    handler, _seen = answering(reply(answer))

    with pytest.raises(LlmError):
        adapter(handler).choose_ingredients("x", [Candidate(key="i1", text="Amlodipine")])


# --- failures and the retry -------------------------------------------------------------


def test_a_timeout_is_retried_once_and_then_gives_llm_error():
    tries = []

    def handler(request: httpx.Request) -> httpx.Response:
        tries.append(request)
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(LlmError):
        adapter(handler).possible_interactions([("A", "B")])
    assert len(tries) == 2


def test_a_server_error_is_retried_and_a_good_second_answer_is_used():
    answers = [
        httpx.Response(503, json={"error": {"status": "UNAVAILABLE"}}),
        httpx.Response(200, json=reply({"interacting": ["p1"]})),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return answers.pop(0)

    assert adapter(handler).possible_interactions([("A", "B")]) == [True]
    assert answers == []


def test_a_client_error_is_not_retried():
    tries = []

    def handler(request: httpx.Request) -> httpx.Response:
        tries.append(request)
        return httpx.Response(400, json={"error": {"status": "INVALID_ARGUMENT"}})

    with pytest.raises(LlmError) as error:
        adapter(handler).possible_interactions([("A", "B")])
    assert len(tries) == 1
    assert KEY not in str(error.value)  # the key never appears in a message


def test_the_model_id_is_the_configured_model():
    handler, _seen = answering(reply({"interacting": []}))

    assert adapter(handler).model_id == MODEL  # stored with every AI warning
    assert adapter(handler).enabled is True


# --- settings ---------------------------------------------------------------------------


def base_settings(tmp_path) -> dict:
    return {
        "_env_file": None,
        "database_url": "postgresql://x",
        "jwt_secret_key": "k" * 32,
        "storage_dir": tmp_path,
    }


def test_gemini_needs_a_key(tmp_path):
    base = base_settings(tmp_path)

    with pytest.raises(ValidationError, match="GEMINI_API_KEY"):
        Settings(**base, llm_provider="gemini")

    settings = Settings(**base, llm_provider="gemini", gemini_api_key=KEY)
    assert settings.gemini_model == MODEL  # the default recorded in the M5 record
    assert settings.gemini_api_key.get_secret_value() == KEY
    assert "test-key" not in repr(settings)  # SecretStr keeps it out of logs


def test_the_configured_provider_is_built_once(monkeypatch, tmp_path):
    from app.adapters import llm as llm_module

    monkeypatch.setattr(
        llm_module,
        "get_settings",
        lambda: Settings(**base_settings(tmp_path), llm_provider="gemini", gemini_api_key=KEY),
    )
    llm_module._gemini.cache_clear()
    try:
        first, second = llm_module.get_llm(), llm_module.get_llm()
        assert isinstance(first, GeminiLlm)
        assert first is second  # one client, reused
        assert first.model_id == MODEL
    finally:
        llm_module._gemini.cache_clear()


def test_the_retry_waits_first(monkeypatch):
    """A refused request (429, the free key's per-minute limit) is asked again only after
    a wait; asking again in the same instant would be refused again."""
    waited = []
    monkeypatch.setattr("app.adapters.gemini.time.sleep", waited.append)
    answers = [
        httpx.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED"}}),
        httpx.Response(200, json=reply({"interacting": []})),
    ]

    slow = GeminiLlm(
        api_key=SecretStr(KEY),
        model=MODEL,
        retry_delay_seconds=2.5,
        transport=httpx.MockTransport(lambda request: answers.pop(0)),
    )

    assert slow.possible_interactions([("A", "B")]) == [False]
    assert waited == [2.5]


# --- structure_instruction (M7 voice instructions, FR-059) ---------------------------------


def test_structure_instruction_sends_the_transcript_hints_and_schema():
    answer = {
        "goals": "",
        "patient_instructions": "Concor 2.5 mg once daily",
        "rehab_instructions": "",
        "precautions": "",
    }
    handler, seen = answering(reply(answer))

    got = adapter(handler).structure_instruction(
        "[PATIENT] takes concor 2.5 daily", "patient", ["Concor (كونكور)"]
    )

    assert got == answer
    [request] = seen
    body = json.loads(request.content)
    schema = body["generationConfig"]["responseJsonSchema"]
    assert schema["required"] == [
        "goals",
        "patient_instructions",
        "rehab_instructions",
        "precautions",
    ]
    text = body["contents"][0]["parts"][0]["text"]
    assert "[PATIENT] takes concor 2.5 daily" in text
    assert "- Concor (كونكور)" in text
    assert "Use only what the transcript says" in text
    assert "addressed to the patient" in text


def test_structure_instruction_puts_every_hint_in_the_prompt():
    # The whole brand list (45 products) is sent for every transcript.
    hints = [f"Brand{n} (براند{n})" for n in range(45)]
    handler, seen = answering(reply(dict.fromkeys(["goals"], "x")))
    adapter(handler).structure_instruction("كلكوفج مرتين في اليوم", "patient", hints)
    text = json.loads(seen[0].content)["contents"][0]["parts"][0]["text"]
    assert all(f"- {h}\n" in text for h in hints)
    assert "كلكوفج مرتين في اليوم" in text


def test_structure_instruction_without_hints_says_none():
    handler, seen = answering(reply(dict.fromkeys(["goals"], "x")))
    adapter(handler).structure_instruction("walk daily", "physiotherapist", [])
    text = json.loads(seen[0].content)["contents"][0]["parts"][0]["text"]
    assert "- (none)" in text
    assert "addressed to the physiotherapist" in text


def test_structure_instruction_errors_raise_llm_error():
    handler, _ = answering({"error": "x"}, status=400)
    with pytest.raises(LlmError):
        adapter(handler).structure_instruction("walk daily", "patient", [])
