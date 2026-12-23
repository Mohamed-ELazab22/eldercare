"""LLM provider behind one small interface (M5 points E and G; FR-045, FR-045a, ADR-027).

The rest of the app asks only two questions, and sends only medicine names, never
patient data (rule 7):
- choose_products: which of these candidate catalog products might the typed name mean?
- possible_interaction: might these two generic ingredients interact?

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
PROMPT_VERSION = "m5-1"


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
    model_id: str

    def choose_products(self, typed_name: str, candidates: list[Candidate]) -> list[str]:
        """Keys of the candidates the typed name may mean, best first (may be empty)."""

    def possible_interaction(self, ingredient_a: str, ingredient_b: str) -> bool:
        """True if the model suggests a possible interaction between the two."""


class NoLlm:
    """LLM_PROVIDER=none: the AI steps are switched off."""

    enabled = False
    model_id = "none"

    def choose_products(self, typed_name: str, candidates: list[Candidate]) -> list[str]:
        raise LlmError("No LLM provider is configured.")

    def possible_interaction(self, ingredient_a: str, ingredient_b: str) -> bool:
        raise LlmError("No LLM provider is configured.")


@dataclass
class FakeLlm:
    """For tests only. Answers come from the fields below, and every call is recorded in
    `calls`, so tests can check exactly what would have been sent to a provider.

    - choices: typed name (lower case) -> candidate texts to choose, best first; a text
      that is not among the candidates is still returned (as "c999"), to test that the
      caller discards it.
    - interactions: pairs of ingredient names (any order, lower case) that "interact".
    - fail: raise LlmError on every call (a timeout or provider error).
    """

    choices: dict[str, list[str]] = field(default_factory=dict)
    interactions: set[frozenset[str]] = field(default_factory=set)
    fail: bool = False
    calls: list[tuple] = field(default_factory=list)
    enabled: bool = True
    model_id: str = "fake-llm"

    def choose_products(self, typed_name: str, candidates: list[Candidate]) -> list[str]:
        self.calls.append(("choose_products", typed_name, tuple(candidates)))
        if self.fail:
            raise LlmError("Fake failure.")
        by_text = {c.text.lower(): c.key for c in candidates}
        wanted = self.choices.get(typed_name.lower(), [])
        return [by_text.get(text.lower(), "c999") for text in wanted]

    def possible_interaction(self, ingredient_a: str, ingredient_b: str) -> bool:
        self.calls.append(("possible_interaction", ingredient_a, ingredient_b))
        if self.fail:
            raise LlmError("Fake failure.")
        return frozenset((ingredient_a.lower(), ingredient_b.lower())) in self.interactions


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
