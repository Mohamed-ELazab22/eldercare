"""Google Gemini behind the LlmAdapter interface (M5 PR 3; FR-045, FR-045a, ADR-027).

One HTTP request per question, to the Gemini `generateContent` endpoint, asking for
structured JSON output so the answer is a small object and never free text:

- choose_products -> {"keys": ["c3", "c1"]}       (keys of offered candidates only)
- possible_interaction -> {"possible_interaction": true}

Rules this module follows:
- **Only medicine names are sent.** No patient name, id, age, diagnosis or dosage ever
  reaches the provider (rule 7). The callers pass names; nothing else is added here.
- Nothing from the answer is shown as text. The callers use the boolean or the keys;
  the warning's wording is fixed in `modules/safety/ai_warnings.py` (M5 point E).
- Every failure (timeout, HTTP error, blocked prompt, invalid JSON, missing field)
  raises LlmError, and the callers then show nothing from the LLM.
- The API key is read from the environment (`.env`) as a SecretStr, sent in the
  `x-goog-api-key` header, and never logged or put in an exception message.

One retry, after a short wait, on a transport error or on a 429/5xx answer, because a
single lost request should not cost the doctor the AI step. A clear client error (400,
403) is not retried. A free API key has a low per-minute limit, so bursts of questions
(the AI warning asks about up to 10 pairs) can still be refused; the caller then shows
nothing, which is the honest outcome.
"""

import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx2 as httpx
from pydantic import SecretStr

from app.adapters.llm import Candidate, LlmError

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
RETRY_STATUS = {408, 429, 500, 502, 503, 504}

# The provider is asked to answer with JSON only; these schemas are what we accept back.
INTERACTION_SCHEMA = {
    "type": "object",
    "properties": {"possible_interaction": {"type": "boolean"}},
    "required": ["possible_interaction"],
}
PRODUCT_SCHEMA = {
    "type": "object",
    "properties": {"keys": {"type": "array", "items": {"type": "string"}}},
    "required": ["keys"],
}

INTERACTION_PROMPT = (
    "You are helping a doctor review a prescription. Two medicines are given by their "
    "international non-proprietary names only.\n"
    "Question: might taking both together cause a clinically relevant drug-drug "
    "interaction?\n"
    "Answer true only if you are aware of a described interaction between them. Answer "
    "false if you are not aware of one, or if you are unsure.\n"
    "Answer with JSON only, no explanation.\n\n"
    "Medicine A: {a}\n"
    "Medicine B: {b}"
)
PRODUCT_PROMPT = (
    "A doctor typed a medicine name into a search field. It may be misspelled, written "
    "in Arabic, or be a brand or an active ingredient.\n"
    "Below is a numbered list of the medicines in our catalog. Choose the entries the "
    "typed name may mean, best first, and answer with their keys only. Choose nothing "
    "if none of them fits. Never invent a key.\n"
    "Answer with JSON only, no explanation.\n\n"
    "Typed name: {typed}\n\n"
    "Catalog:\n{catalog}"
)


@dataclass
class GeminiLlm:
    """LLM_PROVIDER=gemini. `transport` is only for tests, which pass a mock transport
    so that no test ever reaches the real provider."""

    api_key: SecretStr
    model: str
    timeout_seconds: float = 10.0
    # Waited before the single retry. A rate-limited (429) or briefly failing provider
    # answers nothing if it is asked again in the same instant; tests set this to 0.
    retry_delay_seconds: float = 1.0
    transport: httpx.BaseTransport | None = None
    enabled: bool = True
    _client: httpx.Client | None = field(default=None, init=False, repr=False)

    @property
    def model_id(self) -> str:
        """Stored with every AI warning, so a recorded warning says which model gave it."""
        return self.model

    def choose_products(self, typed_name: str, candidates: list[Candidate]) -> list[str]:
        catalog = "\n".join(f"{c.key}: {c.text}" for c in candidates)
        answer = self._ask(PRODUCT_PROMPT.format(typed=typed_name, catalog=catalog), PRODUCT_SCHEMA)
        keys = answer.get("keys")
        if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
            raise LlmError("The provider did not answer with a list of keys.")
        # The caller discards any key that is not one of the offered candidates.
        return keys

    def possible_interaction(self, ingredient_a: str, ingredient_b: str) -> bool:
        answer = self._ask(
            INTERACTION_PROMPT.format(a=ingredient_a, b=ingredient_b), INTERACTION_SCHEMA
        )
        value = answer.get("possible_interaction")
        if not isinstance(value, bool):
            raise LlmError("The provider did not answer with possible_interaction.")
        return value

    # --- HTTP ---------------------------------------------------------------------

    def client(self) -> httpx.Client:
        """One client, reused across calls (httpx2 clients are safe to share)."""
        if self._client is None:
            self._client = httpx.Client(
                base_url=BASE_URL,
                timeout=httpx.Timeout(self.timeout_seconds),
                transport=self.transport,
                headers={
                    # SecretStr keeps the key out of logs and reprs; it is read only here.
                    "x-goog-api-key": self.api_key.get_secret_value(),
                    "Content-Type": "application/json",
                },
            )
        return self._client

    def _ask(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
            },
        }
        response = self._post(body)
        return _parse(response)

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        url = f"/models/{self.model}:generateContent"
        last = ""
        for attempt in (1, 2):  # one retry
            try:
                response = self.client().post(url, json=body)
            except httpx.HTTPError as error:  # timeout, connection problem
                last = type(error).__name__
            else:
                if response.status_code == 200:
                    return response
                # The body may quote the request; the status alone is enough to log.
                last = f"HTTP {response.status_code}"
                if response.status_code not in RETRY_STATUS:
                    break
            if attempt == 2:
                break
            time.sleep(self.retry_delay_seconds)
        raise LlmError(f"Gemini did not answer ({last}).")


def _parse(response: httpx.Response) -> dict[str, Any]:
    """The JSON object the model returned, or LlmError."""
    try:
        data = response.json()
    except ValueError as error:
        raise LlmError("Gemini sent no JSON.") from error
    if not isinstance(data, dict):
        raise LlmError("Gemini sent no JSON object.")
    if blocked := data.get("promptFeedback", {}).get("blockReason"):
        raise LlmError(f"Gemini blocked the request ({blocked}).")
    candidates = data.get("candidates") or []
    if not candidates:
        raise LlmError("Gemini sent no candidate.")
    finish = candidates[0].get("finishReason")
    if finish not in (None, "STOP"):
        # MAX_TOKENS, SAFETY, ... : the answer is cut off or withheld, so there is none.
        raise LlmError(f"Gemini stopped early ({finish}).")
    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts)
    try:
        answer = json.loads(text)
    except ValueError as error:
        raise LlmError("Gemini sent invalid JSON.") from error
    if not isinstance(answer, dict):
        raise LlmError("Gemini sent no JSON object.")
    return answer
