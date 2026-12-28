"""The ingredient list for a medicine that is not in the catalog (M10-E, ADR-036).

The list is every ingredient the data source knows (a DDInter id: from the eight files or
from a fetched drug page). The doctor may only confirm ingredients from it, so every
confirmed ingredient is one DDInter can be asked about; an ingredient DDInter does not
know cannot be chosen, and that medicine stays free text with an incomplete check.

- search(): the doctor's own pick, by name (typed, fuzzy, with the usual synonyms).
- suggest(): the "AI suggestion". The LLM gets the typed name and the whole list under
  short keys (no database ids, no patient data) and may answer only with those keys;
  anything else is discarded, and a failure gives no suggestion.
- confirmed(): the ingredients a doctor confirmed, checked against the list.
"""

import uuid
from dataclasses import dataclass

from rapidfuzz import fuzz, process
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.llm import Candidate, LlmAdapter, LlmError
from app.core.errors import ApiError
from app.modules.safety.models import Ingredient
from app.modules.safety.normalize import SYNONYMS, normalize

MAX_RESULTS = 10
MAX_SUGGESTIONS = 5
MAX_CONFIRMED = 10
MIN_SCORE = 75


@dataclass(frozen=True)
class ListedIngredient:
    id: uuid.UUID
    name: str


def known(db: Session) -> list[ListedIngredient]:
    """Every ingredient with a DDInter id, by name."""
    rows = db.execute(
        select(Ingredient.id, Ingredient.name)
        .where(Ingredient.ddinter_id.is_not(None))
        .order_by(Ingredient.name, Ingredient.id)
    ).all()
    return [ListedIngredient(id=row.id, name=row.name) for row in rows]


def _key(text: str) -> str:
    return " ".join(normalize(text).words)


def search(db: Session, text: str) -> list[ListedIngredient]:
    """Up to MAX_RESULTS ingredients for a typed name, best first: names that start with
    it, then names that contain it, then close spellings."""
    query = _key(text)
    query = SYNONYMS.get(query, query)
    if not query:
        return []
    listed = known(db)
    keys = [_key(item.name) for item in listed]
    starts = [i for i, key in enumerate(keys) if key.startswith(query)]
    contains = [i for i, key in enumerate(keys) if query in key and i not in set(starts)]
    chosen = sorted(starts, key=lambda i: len(keys[i])) + sorted(
        contains, key=lambda i: len(keys[i])
    )
    if len(chosen) < MAX_RESULTS:
        taken = set(chosen)
        for _key_text, score, i in process.extract(
            query, keys, scorer=fuzz.ratio, limit=MAX_RESULTS * 2
        ):
            if score >= MIN_SCORE and i not in taken:
                chosen.append(i)
                taken.add(i)
    return [listed[i] for i in chosen[:MAX_RESULTS]]


def suggest(db: Session, llm: LlmAdapter, typed_name: str) -> list[ListedIngredient]:
    """The LLM's choice from the whole list, or nothing (no provider, a failure, or no
    answer from the list)."""
    if not llm.enabled:
        return []
    listed = known(db)
    by_key = {f"i{n}": item for n, item in enumerate(listed, start=1)}
    offered = [Candidate(key=key, text=item.name) for key, item in by_key.items()]
    try:
        keys = llm.choose_ingredients(typed_name, offered)
    except LlmError:
        return []
    except Exception:  # noqa: BLE001 - a broken provider must never break the screen
        return []
    if not isinstance(keys, list):
        return []
    chosen: list[ListedIngredient] = []
    for key in keys:
        item = by_key.get(key) if isinstance(key, str) else None
        if item is not None and item not in chosen:
            chosen.append(item)
    return chosen[:MAX_SUGGESTIONS]


def confirmed(db: Session, ids: list[uuid.UUID]) -> list[Ingredient]:
    """The confirmed ingredients, in the given order; 422 if any is not on the list."""
    rows = {
        row.id: row
        for row in db.scalars(
            select(Ingredient).where(Ingredient.id.in_(ids), Ingredient.ddinter_id.is_not(None))
        )
    }
    if len(rows) != len(set(ids)):
        raise ApiError(
            422,
            "ingredient_not_in_list",
            "Choose the ingredients from the list: one of them is not known to the data source.",
        )
    return [rows[i] for i in dict.fromkeys(ids)]
