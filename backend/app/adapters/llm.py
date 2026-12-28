"""LLM provider behind one small interface (M5 points E and G; FR-045, FR-045a, ADR-027).

The rest of the app asks only four questions, and never sends patient names or
identifiers (rule 7):
- choose_products: which of these candidate catalog products might the typed name mean?
- choose_ingredients (M10-E, ADR-036): for a medicine the catalog does not have, which
  of these ingredients (the whole DDInter ingredient list) are its active ingredients?
  The doctor confirms or corrects before anything is checked.
- possible_interactions: of these ingredient pairs, which might interact? One safety
  check asks about all its uncovered pairs (at most 10) in a single call.
- structure_instruction (M7, FR-059): turn a doctor's dictated instruction (the
  transcript, with the patient's name already replaced) into the four draft fields,
  with catalog medicine names offered as spelling hints. The doctor reviews and approves.

Providers (setting LLM_PROVIDER):
- "none" (default): no LLM; `enabled` is False and the AI steps are skipped.
- "fake": deterministic answers for tests; refused when ENVIRONMENT=production.
- "gemini": Google Gemini (`adapters/gemini.py`), with GEMINI_API_KEY from `.env`.

An adapter raises LlmError when the provider fails, times out or answers invalidly; the
callers then show nothing from the LLM.
"""

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Annotated, Protocol

from fastapi import Depends

from app.core.config import get_settings

# Changes whenever the questions sent to the provider change; stored with each AI warning.
# m5-2: the interaction question asks about a whole list of pairs in one call (was one
# call per pair in m5-1).
PROMPT_VERSION = "m5-2"
# The instruction-structuring question (M7); stored with every AI draft run.
INSTRUCTION_PROMPT_VERSION = "m7-2"
INSTRUCTION_FIELDS = ("goals", "patient_instructions", "rehab_instructions", "precautions")


class LlmError(Exception):
    """The provider failed, timed out, or gave an invalid answer."""


@dataclass(frozen=True)
class Candidate:
    """One catalog product offered to the LLM. `key` is a short local key (c1, c2, ...)
    so no database id leaves the server; `text` is names and strength only."""

    key: str
    text: str


class LlmAdapter(Protocol):
    enabled: bool
    provider: str
    model_id: str

    def choose_products(self, typed_name: str, candidates: list[Candidate]) -> list[str]:
        """Keys of the candidates the typed name may mean, best first (may be empty)."""

    def choose_ingredients(self, typed_name: str, candidates: list[Candidate]) -> list[str]:
        """Keys of the listed ingredients that are the typed medicine's active ingredients
        (may be empty)."""

    def possible_interactions(self, pairs: list[tuple[str, str]]) -> list[bool]:
        """One answer per given pair, in the same order: True where the model suggests a
        possible interaction. Asked once for the whole list."""

    def structure_instruction(
        self, transcript: str, recipient: str, medicine_hints: list[str]
    ) -> dict:
        """The provider's raw answer: an object with the four instruction fields. The
        caller validates it (and asks once more if it is invalid)."""


class NoLlm:
    """LLM_PROVIDER=none: the AI steps are switched off."""

    enabled = False
    provider = "none"
    model_id = "none"

    def choose_products(self, typed_name: str, candidates: list[Candidate]) -> list[str]:
        raise LlmError("No LLM provider is configured.")

    def choose_ingredients(self, typed_name: str, candidates: list[Candidate]) -> list[str]:
        raise LlmError("No LLM provider is configured.")

    def possible_interactions(self, pairs: list[tuple[str, str]]) -> list[bool]:
        raise LlmError("No LLM provider is configured.")

    def structure_instruction(
        self, transcript: str, recipient: str, medicine_hints: list[str]
    ) -> dict:
        raise LlmError("No LLM provider is configured.")


@dataclass
class FakeLlm:
    """For tests only. Answers come from the fields below, and every call is recorded in
    `calls`, so tests can check exactly what would have been sent to a provider.

    - choices: typed name (lower case) -> candidate texts to choose, best first; a text
      that is not among the candidates is still returned (as "c999"), to test that the
      caller discards it.
    - ingredients: typed name (lower case) -> ingredient names to choose; a name that
      is not listed comes back as "i999", to test that the caller discards it.
    - interactions: pairs of ingredient names (any order, lower case) that "interact".
    - fail: raise LlmError on every call (a timeout or provider error).
    - drafts: answers to structure_instruction, used in order (the last one repeats);
      by default the transcript goes into the field for the recipient.
    """

    choices: dict[str, list[str]] = field(default_factory=dict)
    ingredients: dict[str, list[str]] = field(default_factory=dict)
    interactions: set[frozenset[str]] = field(default_factory=set)
    fail: bool = False
    drafts: list[dict] = field(default_factory=list)
    calls: list[tuple] = field(default_factory=list)
    enabled: bool = True
    provider: str = "fake"
    model_id: str = "fake-llm"

    def choose_products(self, typed_name: str, candidates: list[Candidate]) -> list[str]:
        self.calls.append(("choose_products", typed_name, tuple(candidates)))
        if self.fail:
            raise LlmError("Fake failure.")
        by_text = {c.text.lower(): c.key for c in candidates}
        wanted = self.choices.get(typed_name.lower(), [])
        return [by_text.get(text.lower(), "c999") for text in wanted]

    def choose_ingredients(self, typed_name: str, candidates: list[Candidate]) -> list[str]:
        self.calls.append(("choose_ingredients", typed_name, tuple(candidates)))
        if self.fail:
            raise LlmError("Fake failure.")
        by_text = {c.text.lower(): c.key for c in candidates}
        wanted = self.ingredients.get(typed_name.lower(), [])
        return [by_text.get(text.lower(), "i999") for text in wanted]

    def possible_interactions(self, pairs: list[tuple[str, str]]) -> list[bool]:
        self.calls.append(("possible_interactions", tuple(pairs)))
        if self.fail:
            raise LlmError("Fake failure.")
        return [frozenset((a.lower(), b.lower())) in self.interactions for a, b in pairs]

    def structure_instruction(
        self, transcript: str, recipient: str, medicine_hints: list[str]
    ) -> dict:
        self.calls.append(("structure_instruction", transcript, recipient, tuple(medicine_hints)))
        if self.fail:
            raise LlmError("Fake failure.")
        if self.drafts:
            n = sum(1 for c in self.calls if c[0] == "structure_instruction") - 1
            return self.drafts[min(n, len(self.drafts) - 1)]
        key = "rehab_instructions" if recipient == "physiotherapist" else "patient_instructions"
        return {"goals": "", "patient_instructions": "", "rehab_instructions": "", key: transcript}


@lru_cache
def _gemini() -> LlmAdapter:
    """Built once, so its HTTP connection is reused across requests."""
    from app.adapters.gemini import GeminiLlm  # imported here: only this provider needs httpx

    settings = get_settings()
    assert settings.gemini_api_key is not None  # the settings validator requires it
    return GeminiLlm(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.gemini_timeout_seconds,
    )


def get_llm() -> LlmAdapter:
    """FastAPI dependency: the configured provider. Tests override it."""
    provider = get_settings().llm_provider
    if provider == "fake":
        return FakeLlm()
    if provider == "gemini":
        return _gemini()
    return NoLlm()


def get_warning_llm(llm: Annotated[LlmAdapter, Depends(get_llm)]) -> LlmAdapter | None:
    """FastAPI dependency: the provider for the "AI warning, unverified" (FR-045a), or
    None while AI_WARNING_ENABLED is false (until the ADR-027 evaluation passes) or no
    provider is configured."""
    if get_settings().ai_warning_enabled and llm.enabled:
        return llm
    return None
