"""/catalog/search (FR-038) and the safety-check endpoints (FR-039–FR-044).

The catalog holds no patient data: any doctor (choosing a medicine) or patient (linking
a personal reminder, M5 decision 10) may search it. Physiotherapists have no use for it.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.adapters.llm import LlmAdapter, get_llm, get_warning_llm
from app.core.access import patient_access, require_roles
from app.core.database import get_db
from app.core.rate_limit import suggest_limit
from app.core.roles import Role
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.safety import catalog, checks, ingredient_list, suggest
from app.modules.safety.schemas import (
    CatalogItem,
    CatalogMatch,
    CatalogSearchResult,
    CatalogSuggestResult,
    CheckCreate,
    CheckOut,
    DecisionCreate,
    IngredientItem,
    IngredientSearchResult,
    IngredientSuggestResult,
    SuggestRequest,
)

Db = Annotated[Session, Depends(get_db)]
Llm = Annotated[LlmAdapter, Depends(get_llm)]
WarningLlm = Annotated[LlmAdapter | None, Depends(get_warning_llm)]
DoctorOrPatient = Annotated[User, Depends(require_roles(Role.DOCTOR, Role.PATIENT))]
Doctor = Annotated[User, Depends(require_roles(Role.DOCTOR))]
ReadMedications = Annotated[uuid.UUID, Depends(patient_access(Scope.MEDICATIONS, "read"))]
WriteMedications = Annotated[uuid.UUID, Depends(patient_access(Scope.MEDICATIONS, "write"))]

catalog_router = APIRouter(prefix="/catalog", tags=["safety check"])


@catalog_router.get("/search")
def search_catalog(
    user: DoctorOrPatient,
    db: Db,
    q: Annotated[str, Query(min_length=2, max_length=100, description="Typed medicine name")],
) -> CatalogSearchResult:
    """Up to 10 catalog products for a typed name (English or Arabic brand name, or a
    generic name), best first. Only the first can be `confident`; the doctor always
    confirms the product before a check runs."""
    matches = catalog.search(catalog.load_index(db), q)
    return CatalogSearchResult(
        query=q,
        items=[
            CatalogMatch(**_item(m.product).model_dump(), score=m.score, confident=m.confident)
            for m in matches
        ],
    )


@catalog_router.post("/suggest")
@suggest_limit
def suggest_products(
    request: Request, user: Doctor, body: SuggestRequest, db: Db, llm: Llm
) -> CatalogSuggestResult:
    """Ask the LLM which catalog products a typed name may mean, when search has no
    confident match (FR-045). Only the typed name and catalog names are sent, never
    patient data. Show the results labelled "AI suggestion"; the doctor confirms."""
    chosen = suggest.suggest(catalog.load_index(db), llm, body.query)
    return CatalogSuggestResult(
        query=body.query, available=llm.enabled, items=[_item(p) for p in chosen]
    )


@catalog_router.get("/ingredients")
def search_ingredients(
    user: Doctor,
    db: Db,
    q: Annotated[str, Query(min_length=2, max_length=100, description="Typed ingredient name")],
) -> IngredientSearchResult:
    """Up to 10 ingredients from the list (every ingredient DDInter knows), best first, for
    a medicine that is not in the catalog (ADR-036). The doctor picks or corrects the
    active ingredients here; only these can be confirmed."""
    items = [IngredientItem(id=i.id, name=i.name) for i in ingredient_list.search(db, q)]
    return IngredientSearchResult(query=q, items=items)


@catalog_router.post("/ingredient-suggestions")
@suggest_limit
def suggest_ingredients(
    request: Request, user: Doctor, body: SuggestRequest, db: Db, llm: Llm
) -> IngredientSuggestResult:
    """Ask the LLM for the active ingredients of a medicine the catalog does not have
    (ADR-036). It may choose only from the ingredient list; only the typed name and the
    list are sent, never patient data. Show the result labelled "AI suggestion": nothing
    is checked until the doctor confirms or corrects it."""
    chosen = ingredient_list.suggest(db, llm, body.query)
    return IngredientSuggestResult(
        query=body.query,
        available=llm.enabled,
        items=[IngredientItem(id=i.id, name=i.name) for i in chosen],
    )


def _item(product: catalog.IndexedProduct) -> CatalogItem:
    return CatalogItem(
        id=product.id,
        product_code=product.product_code,
        kind=product.kind,
        display_name=product.display_name,
        brand_name_en=product.brand_name_en,
        brand_name_ar=product.brand_name_ar,
        strength=product.strength,
        dosage_form=product.dosage_form,
        ingredients=list(product.ingredients),
        source_reference=product.source_reference,
    )


# --- safety checks on one patient (FR-039–FR-044) ---------------------------------------
# Only a doctor with an active relationship and the medications scope. `user` stays
# before `patient_id` so the role is checked first.

checks_router = APIRouter(prefix="/patients/{patient_id}/safety-checks", tags=["safety check"])


@checks_router.post("", status_code=201)
def run_check(
    user: Doctor, patient_id: WriteMedications, body: CheckCreate, db: Db, llm: WarningLlm
) -> CheckOut:
    """Compare a proposed medicine with the patient's active medications from every doctor
    and the reminders the patient shares. Findings come only from the DDInter
    downloadable dataset and the catalog; pairs the data does not cover are listed as
    gaps ("review manually"), never as "no findings". When switched on, an uncovered pair
    may also get an "AI warning, unverified" (FR-045a), which is never a finding.
    Nothing is blocked (FR-046)."""
    return checks.run_safety_check(db, user, patient_id, body, llm)


@checks_router.get("/{check_id}")
def get_check(user: Doctor, patient_id: ReadMedications, check_id: uuid.UUID, db: Db) -> CheckOut:
    """One of your own checks for this patient."""
    return checks.get_check(db, user, patient_id, check_id)


@checks_router.post("/{check_id}/decision")
def decide(
    user: Doctor, patient_id: WriteMedications, check_id: uuid.UUID, body: DecisionCreate, db: Db
) -> CheckOut:
    """Proceed, modify or cancel (FR-043). Proceeding with a Major finding needs a reason.
    The decision is final."""
    return checks.decide(db, user, patient_id, check_id, body)
