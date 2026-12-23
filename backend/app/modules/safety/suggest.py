"""AI name suggestions for the catalog search (FR-045, M5 point G).

Used only when search finds no confident match. The LLM gets the typed name and up to
MAX_CANDIDATES catalog products (names and strength only, under short local keys) and
may answer only with those keys. Any other answer is discarded; a failure gives no
suggestions. The doctor always confirms the product (FR-038), and the app labels these
results "AI suggestion".
"""

from app.adapters.llm import Candidate, LlmAdapter, LlmError
from app.modules.safety import catalog

MAX_CANDIDATES = 50
MAX_SUGGESTIONS = 5


def candidate_text(product: catalog.IndexedProduct) -> str:
    parts = [product.display_name]
    if product.brand_name_ar:
        parts.append(product.brand_name_ar)
    if product.kind == "brand" and product.ingredients:
        parts.append(" + ".join(product.ingredients))
    if product.strength:
        parts.append(product.strength)
    return " | ".join(parts)


def suggest(
    index: tuple[catalog.IndexedProduct, ...], llm: LlmAdapter, typed_name: str
) -> list[catalog.IndexedProduct]:
    if not llm.enabled:
        return []
    found = catalog.search(index, typed_name)
    if found and found[0].confident:
        return []  # search already has an answer; the LLM is not asked

    products = catalog.candidates(index, typed_name, MAX_CANDIDATES)
    by_key = {f"c{n}": product for n, product in enumerate(products, start=1)}
    offered = [Candidate(key=key, text=candidate_text(p)) for key, p in by_key.items()]
    try:
        keys = llm.choose_products(typed_name, offered)
    except LlmError:
        return []
    except Exception:  # noqa: BLE001 - a broken provider must never break the search
        return []
    if not isinstance(keys, list):
        return []

    chosen: list[catalog.IndexedProduct] = []
    for key in keys:
        product = by_key.get(key) if isinstance(key, str) else None
        if product is not None and product not in chosen:
            chosen.append(product)
    return chosen[:MAX_SUGGESTIONS]
