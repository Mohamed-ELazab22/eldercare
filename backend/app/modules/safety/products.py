"""Loading catalog products with their ingredients, for checks and for responses."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.modules.safety.engine import IngredientInfo
from app.modules.safety.models import CatalogProduct, CatalogProductIngredient, Ingredient
from app.modules.safety.schemas import CatalogItem


@dataclass(frozen=True)
class ProductInfo:
    id: uuid.UUID
    product_code: str
    kind: str
    display_name: str
    brand_name_en: str | None
    brand_name_ar: str | None
    strength: str | None
    dosage_form: str | None
    source_reference: str
    is_active: bool
    ingredients: tuple[IngredientInfo, ...]


def ingredient_info(ingredient: Ingredient) -> IngredientInfo:
    """What the check engine needs to know about one ingredient."""
    return IngredientInfo(
        id=ingredient.id,
        name=ingredient.name,
        in_source=ingredient.ddinter_id is not None,
        atc_codes=tuple(ingredient.atc_codes),
        full_list_groups=tuple(ingredient.full_list_groups),
        full_list_from_page=ingredient.ddinter_pages_version is not None,
    )


def load(db: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, ProductInfo]:
    ids = set(ids)
    if not ids:
        return {}
    ingredients: dict[uuid.UUID, list[IngredientInfo]] = {pid: [] for pid in ids}
    rows = db.execute(
        select(CatalogProductIngredient.product_id, Ingredient)
        .join(Ingredient, Ingredient.id == CatalogProductIngredient.ingredient_id)
        .where(CatalogProductIngredient.product_id.in_(ids))
        .order_by(Ingredient.name)
    )
    for product_id, ingredient in rows:
        ingredients[product_id].append(ingredient_info(ingredient))
    result = {}
    for product in db.scalars(select(CatalogProduct).where(CatalogProduct.id.in_(ids))):
        found = tuple(ingredients[product.id])
        display = product.brand_name_en or " + ".join(i.name for i in found)
        result[product.id] = ProductInfo(
            id=product.id,
            product_code=product.product_code,
            kind=product.kind,
            display_name=display,
            brand_name_en=product.brand_name_en,
            brand_name_ar=product.brand_name_ar,
            strength=product.strength,
            dosage_form=product.dosage_form,
            source_reference=product.source_reference,
            is_active=product.is_active,
            ingredients=found,
        )
    return result


def active_product(db: Session, product_id: uuid.UUID) -> ProductInfo:
    """A product that can be chosen now (422 otherwise: the client sent a bad id)."""
    product = load(db, {product_id}).get(product_id)
    if product is None or not product.is_active:
        raise ApiError(422, "product_not_found", "This medicine is not in the catalog.")
    return product


def minimum_ref(product: ProductInfo) -> dict:
    return {
        "product_id": str(product.id),
        "product_code": product.product_code,
        "name": product.display_name,
        "strength": product.strength,
        "ingredients": [i.name for i in product.ingredients],
    }


def catalog_item(product: ProductInfo) -> CatalogItem:
    return CatalogItem(
        id=product.id,
        product_code=product.product_code,
        kind=product.kind,
        display_name=product.display_name,
        brand_name_en=product.brand_name_en,
        brand_name_ar=product.brand_name_ar,
        strength=product.strength,
        dosage_form=product.dosage_form,
        ingredients=[i.name for i in product.ingredients],
        source_reference=product.source_reference,
    )
