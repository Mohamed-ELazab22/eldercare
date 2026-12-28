"""Request and response bodies for the catalog and the safety check (FR-038–FR-046)."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.auth.schemas import StrictModel
from app.modules.records.schemas import UtcDatetime, _text


class CatalogItem(BaseModel):
    id: uuid.UUID
    product_code: str
    kind: Literal["brand", "generic"]
    display_name: str = Field(description="Brand name, or the ingredient name of a generic entry.")
    brand_name_en: str | None
    brand_name_ar: str | None
    strength: str | None
    dosage_form: str | None
    ingredients: list[str] = Field(description="DDInter ingredient names.")
    source_reference: str = Field(description='"team-verified" (brand list) or "DDInter".')


class CatalogMatch(CatalogItem):
    score: float = Field(description="0-100; higher is closer to what was typed.")
    confident: bool = Field(
        description="Only the first result can be confident. It may be pre-selected, but the "
        "doctor still confirms it (FR-038)."
    )


class CatalogSearchResult(BaseModel):
    query: str
    items: list[CatalogMatch]


class IngredientItem(BaseModel):
    id: uuid.UUID
    name: str = Field(description="DDInter's name for the ingredient.")


class IngredientSearchResult(BaseModel):
    """Ingredients from the list (ADR-036), for the doctor's own pick."""

    query: str
    items: list[IngredientItem]


class IngredientSuggestResult(BaseModel):
    """The LLM's choice of active ingredients for a medicine not in the catalog
    (ADR-036). Show it labelled "AI suggestion"; nothing is checked until the doctor
    confirms or corrects it."""

    query: str
    available: bool = Field(description="False when no LLM provider is configured.")
    label: Literal["AI suggestion"] = "AI suggestion"
    items: list[IngredientItem] = Field(
        description="Only ingredients from the list; empty when the LLM chose none, failed "
        "or answered invalidly."
    )


class SuggestRequest(StrictModel):
    query: str = Field(min_length=2, max_length=100, description="Typed medicine name")


class CatalogSuggestResult(BaseModel):
    """LLM name suggestions (FR-045). Show them in their own section labelled
    "AI suggestion"; the doctor still confirms a product."""

    query: str
    available: bool = Field(description="False when no LLM provider is configured.")
    label: Literal["AI suggestion"] = "AI suggestion"
    items: list[CatalogItem] = Field(
        description="Only catalog products; empty when search already has a confident match, "
        "or the LLM chose none, failed or answered invalidly."
    )


# --- safety checks (FR-039–FR-044) ----------------------------------------------------

DecisionReason = _text(500)


IngredientsOriginIn = Literal["ai_suggestion", "doctor_selected"]


class CheckCreate(StrictModel):
    """Exactly one of catalog_product_id (a confirmed product) or entered_name (free text).
    Free text alone is always `incomplete`; with ingredient_ids (ingredients the doctor
    confirmed from the ingredient list, ADR-036) the check runs in full with them. With
    medication_id, the check is for linking that unmapped medication to the product, once
    (M5 decision 9)."""

    catalog_product_id: uuid.UUID | None = None
    entered_name: _text(200) | None = None
    ingredient_ids: list[uuid.UUID] | None = Field(
        default=None,
        min_length=1,
        max_length=10,
        description="Only with entered_name: the active ingredients the doctor confirmed.",
    )
    ingredients_origin: IngredientsOriginIn | None = Field(
        default=None,
        description='With ingredient_ids: "ai_suggestion" when the doctor confirmed the AI '
        'suggestion as it was, otherwise "doctor_selected".',
    )
    medication_id: uuid.UUID | None = Field(
        default=None, description="Only to link an existing unmapped medication."
    )

    @model_validator(mode="after")
    def _one_kind(self) -> "CheckCreate":
        if (self.catalog_product_id is None) == (self.entered_name is None):
            raise ValueError("Give either catalog_product_id or entered_name.")
        if self.medication_id is not None and self.catalog_product_id is None:
            raise ValueError("Linking a medication needs a catalog_product_id.")
        if (self.ingredient_ids is None) != (self.ingredients_origin is None):
            raise ValueError("Give ingredient_ids and ingredients_origin together.")
        if self.ingredient_ids is not None and self.entered_name is None:
            raise ValueError("Confirmed ingredients go with an entered_name.")
        if self.ingredient_ids is not None and len(set(self.ingredient_ids)) != len(
            self.ingredient_ids
        ):
            raise ValueError("Each ingredient once.")
        return self


class FindingOut(BaseModel):
    finding_type: Literal["same_ingredient", "interaction", "allergy", "duplication"]
    proposed_ingredient: str
    existing_ingredient: str = Field(
        description="The compared medicine's ingredient; for an allergy, the allergen as "
        "written in the patient's record."
    )
    existing_medication: dict[str, Any] = Field(
        description='The compared medicine (minimum fields); for an allergy {"kind": '
        '"allergy", "id", "allergen", "severity"} (ADR-034).'
    )
    severity: Literal["major", "moderate", "minor", "unknown"] | None = Field(
        description='"unknown": the source gives no level; show "severity not given by the '
        'source". Null for same_ingredient and duplication. Always "major" for an allergy.'
    )
    source: Literal["ddinter", "catalog", "patient_record"]
    source_version: str
    drug_class: str | None = Field(
        default=None,
        description="Duplication only: DDInter's drug class shared by the two ingredients, "
        "as the drug page writes it.",
    )


class CheckOut(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    kind: Literal["new_medication", "link_product"]
    target_medication_id: uuid.UUID | None
    proposed: dict[str, Any]
    compared: list[dict[str, Any]] = Field(
        description="Medicines visible to this doctor that were compared (minimum fields)."
    )
    status: Literal["findings", "no_findings", "incomplete"]
    has_coverage_gaps: bool
    findings: list[FindingOut]
    coverage_gaps: list[dict[str, Any]] = Field(
        description='Each one is shown as "Not adequately covered by the data source - review '
        'manually", with its reason, whatever the status. Allergy reasons (ADR-034): '
        '"allergy_not_matched" (the allergen names no catalog ingredient), '
        '"allergy_not_checked" (free-text medicine), "allergies_not_shared" (no '
        "medical_records scope)."
    )
    ai_warnings: list[dict[str, Any]] = Field(
        description='"AI warning, unverified" items (ADR-027); never findings. Empty while the '
        "feature is off."
    )
    reason_required: bool = Field(description="True when proceeding needs a reason (Major).")
    source_versions: dict[str, Any]
    decision: Literal["pending", "proceeded", "modified", "cancelled"]
    decision_reason: str | None
    created_at: UtcDatetime
    decided_at: UtcDatetime | None
    used_at: UtcDatetime | None
    valid_until: UtcDatetime = Field(description="A medication must be saved with it before this.")


class DecisionCreate(StrictModel):
    decision: Literal["proceeded", "modified", "cancelled"]
    reason: DecisionReason | None = Field(
        default=None, description="Required to proceed with a Major finding (FR-043)."
    )
