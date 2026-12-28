"""Google Gemini behind the LlmAdapter interface (M5 PR 3; FR-045, FR-045a, ADR-027).

One HTTP request per question, to the Gemini `generateContent` endpoint, asking for
structured JSON output so the answer is a small object and never free text:

- choose_products -> {"keys": ["c3", "c1"]}          (keys of offered candidates only)
- choose_ingredients -> {"keys": ["i812"]}           (keys of listed ingredients only)
- possible_interactions -> {"interacting": ["p2"]}   (ids of the asked pairs only)

One safety check asks about all its uncovered pairs (at most 10) in a single request:
the pairs are numbered p1, p2, ..., and the model answers with the ids it considers
interacting. Ids it did not receive are ignored, and a pair the answer leaves out counts
as "no interaction suggested", so a short or empty answer can never invent a warning.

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

from app.adapters.llm import INSTRUCTION_FIELDS, Candidate, LlmError

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
RETRY_STATUS = {408, 429, 500, 502, 503, 504}

# The provider is asked to answer with JSON only; these schemas are what we accept back.
INTERACTION_SCHEMA = {
    "type": "object",
    "properties": {"interacting": {"type": "array", "items": {"type": "string"}}},
    "required": ["interacting"],
}
PRODUCT_SCHEMA = {
    "type": "object",
    "properties": {"keys": {"type": "array", "items": {"type": "string"}}},
    "required": ["keys"],
}

INSTRUCTION_SCHEMA = {
    "type": "object",
    "properties": {name: {"type": "string"} for name in INSTRUCTION_FIELDS},
    "required": list(INSTRUCTION_FIELDS),
}
# M7 (FR-059). The transcript never contains the patient's name: the caller replaces it
# with [PATIENT] before asking. Only the transcript and catalog medicine names are sent.
INSTRUCTION_PROMPT = (
    "A doctor dictated an instruction, in Egyptian Arabic, English or both. Below is the "
    "automatic transcript, which may contain recognition errors.\n"
    "Put its content into four fields: goals, patient_instructions (what the patient "
    "should do: medicines, doses, times, activity, diet), rehab_instructions (what the "
    "physiotherapist should do), precautions (warnings, things to avoid, when to stop).\n"
    "Rules:\n"
    "- Use only what the transcript says. Never add advice, doses, medicines or warnings "
    "that are not in it. Leave a field empty if the transcript says nothing for it.\n"
    "- Keep every dose, number, time and frequency exactly as said.\n"
    "- Write in the language the doctor used; fix obvious recognition errors only.\n"
    "- Medicine names are often misheard: split into two words, a letter changed or "
    "missing. If a word, or two neighbouring words, sound like one of the medicines "
    "listed below, write that medicine's name exactly as listed, in the script the "
    "doctor used (the English name for Latin script, the Arabic name for Arabic). Do "
    "not add a listed medicine that the doctor did not say.\n"
    "- This instruction is addressed to the {recipient}.\n"
    "Answer with JSON only.\n\n"
    "Medicines in our catalog that may be mentioned:\n{hints}\n\n"
    "Transcript:\n{transcript}"
)

INTERACTION_PROMPT = (
    "You are helping a doctor review a prescription. Below are pairs of medicines, each "
    "given by its international non-proprietary name only, with an id.\n"
    "Question: for which pairs might taking both together cause a clinically relevant "
    "drug-drug interaction?\n"
    "Answer with the ids of those pairs only. Include an id only if you are aware of a "
    "described interaction between that pair; leave it out if you are not aware of one, "
    "or if you are unsure. Answer with an empty list if that is true of every pair.\n"
    "Answer with JSON only, no explanation.\n\n"
    "Pairs:\n{pairs}"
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
# M10-E (ADR-036): the whole ingredient list is sent, so the model can only choose names
# the data source knows. Only the typed medicine name goes with it.
INGREDIENT_PROMPT = (
    "A doctor typed the name of a medicine that is not in our catalog. It may be a brand "
    "name from any country, misspelled, or written in Arabic.\n"
    "Below is a numbered list of active ingredients. Choose the active ingredient(s) of "
    "the typed medicine, and answer with their keys only. A combination product has more "
    "than one. Choose nothing if you do not know the medicine, or if any of its active "
    "ingredients is not in the list. Never invent a key.\n"
    "Answer with JSON only, no explanation.\n\n"
    "Typed name: {typed}\n\n"
    "Ingredients:\n{ingredients}"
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
    provider = "gemini"  # a class attribute, not a dataclass field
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

    def choose_ingredients(self, typed_name: str, candidates: list[Candidate]) -> list[str]:
        listed = "\n".join(f"{c.key}: {c.text}" for c in candidates)
        prompt = INGREDIENT_PROMPT.format(typed=typed_name, ingredients=listed)
        answer = self._ask(prompt, PRODUCT_SCHEMA, timeout_seconds=30.0)
        keys = answer.get("keys")
        if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
            raise LlmError("The provider did not answer with a list of keys.")
        # The caller discards any key that is not one of the listed ingredients.
        return keys

    def possible_interactions(self, pairs: list[tuple[str, str]]) -> list[bool]:
        if not pairs:
            return []
        ids = [f"p{n}" for n in range(1, len(pairs) + 1)]
        listed = "\n".join(f"{i}: {a} + {b}" for i, (a, b) in zip(ids, pairs, strict=True))
        answer = self._ask(INTERACTION_PROMPT.format(pairs=listed), INTERACTION_SCHEMA)
        flagged = answer.get("interacting")
        if not isinstance(flagged, list) or not all(isinstance(i, str) for i in flagged):
            raise LlmError("The provider did not answer with a list of pair ids.")
        # An id we did not ask about is ignored; a missing id means "none suggested".
        chosen = set(flagged)
        return [i in chosen for i in ids]

    def structure_instruction(
        self, transcript: str, recipient: str, medicine_hints: list[str]
    ) -> dict:
        prompt = INSTRUCTION_PROMPT.format(
            recipient="patient" if recipient == "patient" else "physiotherapist",
            hints="\n".join(f"- {h}" for h in medicine_hints) or "- (none)",
            transcript=transcript,
        )
        return self._ask(prompt, INSTRUCTION_SCHEMA, timeout_seconds=30.0)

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

    def _ask(
        self, prompt: str, schema: dict[str, Any], timeout_seconds: float | None = None
    ) -> dict[str, Any]:
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
            },
        }
        response = self._post(body, timeout_seconds)
        return _parse(response)

    def _post(self, body: dict[str, Any], timeout_seconds: float | None = None) -> httpx.Response:
        url = f"/models/{self.model}:generateContent"
        last = ""
        for attempt in (1, 2):  # one retry
            try:
                response = self.client().post(
                    url, json=body, timeout=timeout_seconds or self.timeout_seconds
                )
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
