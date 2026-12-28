"""How much of the catalog the interaction data covers (M10-F, the before/after table).

Every pair of distinct ingredients used by active brand products in the catalog is run
through the real check engine (one ingredient against one ingredient), so the numbers
mean exactly what a doctor would see. Run from backend/ after the imports:

    python -m app.coverage_report

Prints, for the catalog's ingredient pairs:
- findings by severity (the pair is in the data);
- covered with no finding ("no findings from the data source", never "safe");
- not_covered (the data cannot say) and ingredient_not_in_source: the pairs that can
  never be confirmed, which return `incomplete`.
Nothing is written; the output is copied into the M10 record.
"""

from collections import Counter
from itertools import combinations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_session_factory
from app.modules.safety.checks import _pair_lookup, source_versions
from app.modules.safety.engine import Medicine, run_check
from app.modules.safety.importing import BRAND_LIST_SOURCE, DDINTER_SOURCE
from app.modules.safety.models import CatalogProduct, CatalogProductIngredient, Ingredient
from app.modules.safety.products import ingredient_info


def catalog_ingredients(db: Session) -> list[Ingredient]:
    return list(
        db.scalars(
            select(Ingredient)
            .join(CatalogProductIngredient, CatalogProductIngredient.ingredient_id == Ingredient.id)
            .join(CatalogProduct, CatalogProduct.id == CatalogProductIngredient.product_id)
            .where(CatalogProduct.kind == "brand", CatalogProduct.is_active)
            .distinct()
            .order_by(Ingredient.name)
        )
    )


def pair_outcomes(db: Session) -> tuple[int, int, Counter, list[tuple[str, str, str]]]:
    """(ingredients, products, outcome counts, every pair with its outcome)."""
    rows = catalog_ingredients(db)
    products = len(
        db.scalars(
            select(CatalogProduct.id).where(
                CatalogProduct.kind == "brand", CatalogProduct.is_active
            )
        ).all()
    )
    versions = source_versions(db)
    medicines = {row.id: Medicine(ref={}, ingredients=(ingredient_info(row),)) for row in rows}
    counts: Counter = Counter()
    pairs = []
    for a, b in combinations(rows, 2):
        proposed, existing = medicines[a.id], medicines[b.id]
        lookup = _pair_lookup(db, proposed, [existing])
        result = run_check(
            proposed,
            [existing],
            lookup,
            versions[DDINTER_SOURCE],
            versions[BRAND_LIST_SOURCE],
            version_of=lookup.version,
        )
        if result.findings:
            outcome = result.findings[0].severity
        elif result.gaps:
            outcome = result.gaps[0]["reason"]
        else:
            outcome = "no_findings"
        counts[outcome] += 1
        pairs.append((a.name, b.name, outcome))
    return len(rows), products, counts, pairs


def main() -> None:
    with get_session_factory()() as db:
        ingredients, products, counts, _ = pair_outcomes(db)
        versions = source_versions(db)
    total = sum(counts.values())
    never = counts["not_covered"] + counts["ingredient_not_in_source"]
    findings = sum(counts[s] for s in ("major", "moderate", "minor", "unknown"))
    print(f"DDInter: {versions[DDINTER_SOURCE]}")
    print(f"Catalog: {products} active brand products, {ingredients} ingredients, {total} pairs")
    levels = ", ".join(f"{s} {counts[s]}" for s in ("major", "moderate", "minor", "unknown"))
    print(f"Findings: {findings} ({levels})")
    print(f"Covered, no findings from the data source: {counts['no_findings']}")
    print(
        f"Can never be confirmed: {never} of {total} ({100 * never / total:.1f}%):"
        f" not_covered {counts['not_covered']},"
        f" ingredient_not_in_source {counts['ingredient_not_in_source']}"
    )


if __name__ == "__main__":
    main()
