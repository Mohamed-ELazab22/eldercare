"""The "AI warning, unverified" for pairs the data does not cover (FR-045a, ADR-027,
M5 point E).

Only for `not_covered` gaps: both ingredients are in DDInter, the pair is not, and
neither side's full partner list was downloaded. The LLM gets the two generic
ingredient names only. When it answers "possible interaction", a warning with FIXED
text is stored on the check; no other text from the LLM is ever shown. When it answers
no, fails or answers invalidly, nothing is added and the gap's "review manually" stays.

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
    answers: dict[frozenset[str], bool] = {}
    warnings = []
    for gap in gaps:
        if gap["reason"] != "not_covered":
            continue
        a, b = gap["proposed_ingredient"], gap["existing_ingredient"]
        pair = frozenset((a, b))
        if pair not in answers:
            if len(answers) >= MAX_PAIRS:
                continue
            answers[pair] = _ask(llm, a, b)
        if answers[pair]:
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


def _ask(llm: LlmAdapter, a: str, b: str) -> bool:
    try:
        answer = llm.possible_interaction(a, b)
    except LlmError:
        return False
    except Exception:  # noqa: BLE001 - a broken provider must never break the check
        return False
    return answer is True  # anything but a clear "yes" shows nothing
