"""The "AI warning, unverified" for pairs the data does not cover (FR-045a, ADR-027,
M5 point E).

Only for `not_covered` gaps: both ingredients are in DDInter, the pair is not, and
neither side's full partner list was downloaded. The LLM gets the generic ingredient
names only, and all of the check's uncovered pairs (at most MAX_PAIRS) go in ONE call,
so a check costs one request however many gaps it has. For a pair the model suggests as
interacting, a warning with FIXED text is stored on the check; no other text from the
LLM is ever shown. When it suggests nothing, fails or answers invalidly, nothing is
added and the gap's "review manually" stays.

A warning is never a finding: it never changes the status, the coverage gaps, or the
Major reason rule.
"""

from typing import Any

from app.adapters.llm import PROMPT_VERSION, LlmAdapter, LlmError

LABEL = "AI warning, unverified"
TEXT = (
    "AI warning, unverified: an AI model suggests a possible interaction between {a} and "
    "{b}. This is not from the data source. Review manually."
)
MAX_PAIRS = 10  # keeps a check quick; further uncovered pairs keep only their gap


def warnings_for(llm: LlmAdapter | None, gaps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if llm is None:
        return []
    uncovered = [gap for gap in gaps if gap["reason"] == "not_covered"]
    # The same ingredient pair can appear in several gaps (two products of one patient
    # with the same ingredient): ask about each distinct pair once.
    asked: list[tuple[str, str]] = []
    for gap in uncovered:
        pair = (gap["proposed_ingredient"], gap["existing_ingredient"])
        if frozenset(pair) not in {frozenset(p) for p in asked} and len(asked) < MAX_PAIRS:
            asked.append(pair)
    answers = dict(zip([frozenset(p) for p in asked], _ask(llm, asked), strict=True))

    warnings = []
    for gap in uncovered:
        a, b = gap["proposed_ingredient"], gap["existing_ingredient"]
        if answers.get(frozenset((a, b))):
            warnings.append(
                {
                    "label": LABEL,
                    "text": TEXT.format(a=a, b=b),
                    "proposed_ingredient": a,
                    "existing_ingredient": b,
                    "existing": gap.get("existing"),
                    "model_id": llm.model_id,
                    "prompt_version": PROMPT_VERSION,
                }
            )
    return warnings


def _ask(llm: LlmAdapter, pairs: list[tuple[str, str]]) -> list[bool]:
    """One answer per pair. Any failure means "nothing suggested", so a broken provider
    can never break the check and never adds a warning."""
    if not pairs:
        return []
    try:
        answers = llm.possible_interactions(pairs)
    except LlmError:
        return [False] * len(pairs)
    except Exception:  # noqa: BLE001 - a broken provider must never break the check
        return [False] * len(pairs)
    if not isinstance(answers, list) or len(answers) != len(pairs):
        return [False] * len(pairs)
    # Anything but a clear "yes" shows nothing.
    return [answer is True for answer in answers]
