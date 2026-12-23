"""Catalog search (FR-038, M5 point H).

Every active catalog product can be found by its names:
- a brand product by its English and Arabic brand names, and, with a lower weight, by
  its ingredient names (so "warfarin" also offers Marevan, just below the generic entry);
- a generic entry by its DDInter ingredient name.

How one name is scored against the typed query (0-100):
1. each typed name word is compared with the closest word of the catalog name
   (rapidfuzz ratio), and the average is taken;
2. 3 points are taken off for each catalog name word that was not typed (so "Tareg"
   beats "Co-Tareg" for the query "tareg");
3. if the query has numbers (a strength), a product whose strength contains all of them
   gets 2 points, and one whose strength does not gets 10 points off.

A result is `confident` only if its score is at least CONFIDENT_SCORE, every typed name
word matched at least WORD_MATCH, the typed strength (if any) fits, and it is at least
CONFIDENT_LEAD points ahead of the next different product. Even a confident result is
only pre-selected: the doctor always confirms (FR-038). The three numbers were set once
on the M5 name-matching test set and are recorded in the milestone record.
"""

import uuid
from dataclasses import dataclass

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.safety.models import (
    CatalogProduct,
    CatalogProductIngredient,
    DataSource,
    Ingredient,
)
from app.modules.safety.normalize import NUMBER, SYNONYMS, Normalized, normalize

CONFIDENT_SCORE = 90
CONFIDENT_LEAD = 5
WORD_MATCH = 80
INGREDIENT_WEIGHT = 0.9  # a brand found through its ingredient name
MISSING_WORD_PENALTY = 3
STRENGTH_BONUS = 2
STRENGTH_PENALTY = 10
MIN_SCORE = 50  # weaker results are not shown at all
MAX_RESULTS = 10


@dataclass(frozen=True)
class IndexedName:
    name: Normalized
    weight: float


@dataclass(frozen=True)
class IndexedProduct:
    id: uuid.UUID
    product_code: str
    kind: str
    display_name: str
    brand_name_en: str | None
    brand_name_ar: str | None
    strength: str | None
    dosage_form: str | None
    ingredients: tuple[str, ...]
    source_reference: str
    numbers: frozenset[float]
    names: tuple[IndexedName, ...]


@dataclass(frozen=True)
class Match:
    product: IndexedProduct
    score: float
    confident: bool


# One cached index, rebuilt when an import has run since (the data_sources rows change).
_cache: dict[str, object] = {"key": None, "index": ()}


def _index_key(db: Session) -> str:
    rows = db.execute(select(DataSource.name, DataSource.version, DataSource.imported_at)).all()
    return "|".join(sorted(f"{n}:{v}:{t.isoformat()}" for n, v, t in rows))


def load_index(db: Session) -> tuple[IndexedProduct, ...]:
    key = _index_key(db)
    if _cache["key"] != key:
        _cache["index"] = _build_index(db)
        _cache["key"] = key
    return _cache["index"]  # type: ignore[return-value]


def _build_index(db: Session) -> tuple[IndexedProduct, ...]:
    ingredients: dict[uuid.UUID, list[str]] = {}
    query = (
        select(CatalogProductIngredient.product_id, Ingredient.name)
        .join(Ingredient, Ingredient.id == CatalogProductIngredient.ingredient_id)
        .order_by(Ingredient.name)
    )
    for product_id, name in db.execute(query):
        ingredients.setdefault(product_id, []).append(name)

    index = []
    for product in db.scalars(select(CatalogProduct).where(CatalogProduct.is_active.is_(True))):
        names_of = tuple(ingredients.get(product.id, ()))
        if product.kind == "brand":
            names = [
                IndexedName(normalize(n), 1.0)
                for n in (product.brand_name_en, product.brand_name_ar)
                if n
            ]
            names += [IndexedName(normalize(n), INGREDIENT_WEIGHT) for n in names_of]
            display = product.brand_name_en or ""
        else:
            names = [IndexedName(normalize(n), 1.0) for n in names_of]
            display = " + ".join(names_of)
        index.append(
            IndexedProduct(
                id=product.id,
                product_code=product.product_code,
                kind=product.kind,
                display_name=display,
                brand_name_en=product.brand_name_en,
                brand_name_ar=product.brand_name_ar,
                strength=product.strength,
                dosage_form=product.dosage_form,
                ingredients=names_of,
                source_reference=product.source_reference,
                numbers=frozenset(float(n) for n in NUMBER.findall(product.strength or "")),
                names=tuple(names),
            )
        )
    return tuple(index)


def _word_scores(query: Normalized, name: Normalized) -> list[float]:
    return [max(fuzz.ratio(q, w) for w in name.words) for q in query.words]


def _score(query: Normalized, product: IndexedProduct) -> tuple[float, bool]:
    """Best score over the product's names, and whether it qualifies as confident
    (before the lead over the next product is known)."""
    best, best_ok = 0.0, False
    for indexed in product.names:
        if not indexed.name.words:
            continue
        words = _word_scores(query, indexed.name)
        covered = sum(
            1
            for w in indexed.name.words
            if max(fuzz.ratio(w, q) for q in query.words) >= WORD_MATCH
        )
        score = sum(words) / len(words) - MISSING_WORD_PENALTY * (len(indexed.name.words) - covered)
        score *= indexed.weight
        if score > best:
            best, best_ok = score, min(words) >= WORD_MATCH
    strength_fits = True
    if query.numbers and product.numbers:
        strength_fits = query.numbers <= product.numbers
        best += STRENGTH_BONUS if strength_fits else -STRENGTH_PENALTY
    return best, best_ok and strength_fits


def search(index: tuple[IndexedProduct, ...], text: str) -> list[Match]:
    query = normalize(text)
    if not query.words:
        return []
    queries = [query]
    synonym = SYNONYMS.get(query.name)
    if synonym:
        queries.append(Normalized(words=tuple(synonym.split()), numbers=query.numbers))

    scored = []
    for product in index:
        score, ok = max(_score(q, product) for q in queries)
        if score >= MIN_SCORE:
            scored.append((score, ok, product))
    scored.sort(key=lambda item: (-item[0], item[2].display_name, item[2].product_code))
    top = scored[:MAX_RESULTS]

    matches = []
    for position, (score, ok, product) in enumerate(top):
        confident = False
        if position == 0 and ok and score >= CONFIDENT_SCORE:
            runner_up = top[1][0] if len(top) > 1 else 0.0
            confident = score - runner_up >= CONFIDENT_LEAD
        matches.append(
            Match(product=product, score=round(min(score, 100.0), 1), confident=confident)
        )
    return matches


def candidates(index: tuple[IndexedProduct, ...], text: str, limit: int) -> list[IndexedProduct]:
    """What the LLM may choose from (FR-045, M5 PR 1 plan): every brand product, then the
    generic entries closest to the typed name, up to `limit` products in all. Unlike
    search(), weak scores are kept: the LLM is asked exactly when search found no good
    match (for example an Arabic name for a generic)."""
    query = normalize(text)
    brands = sorted(
        (p for p in index if p.kind == "brand"), key=lambda p: (p.display_name, p.product_code)
    )[:limit]
    room = limit - len(brands)
    generics = []
    if room > 0 and query.words:
        queries = [query]
        synonym = SYNONYMS.get(query.name)
        if synonym:
            queries.append(Normalized(words=tuple(synonym.split()), numbers=query.numbers))
        scored = [(max(_score(q, p)[0] for q in queries), p) for p in index if p.kind == "generic"]
        scored.sort(key=lambda item: (-item[0], item[1].display_name, item[1].product_code))
        generics = [p for _score_value, p in scored[:room]]
    return brands + generics
