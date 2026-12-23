"""/catalog/search (FR-038) and the safety-check endpoints (FR-039–FR-044).

The catalog holds no patient data: any doctor (choosing a medicine) or patient (linking
a personal reminder, M5 decision 10) may search it. Physiotherapists have no use for it.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.access import require_roles
from app.core.database import get_db
from app.core.roles import Role
from app.modules.auth.models import User
from app.modules.safety import catalog
from app.modules.safety.schemas import CatalogMatch, CatalogSearchResult

Db = Annotated[Session, Depends(get_db)]
DoctorOrPatient = Annotated[User, Depends(require_roles(Role.DOCTOR, Role.PATIENT))]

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
            CatalogMatch(
                id=m.product.id,
                product_code=m.product.product_code,
                kind=m.product.kind,
                display_name=m.product.display_name,
                brand_name_en=m.product.brand_name_en,
                brand_name_ar=m.product.brand_name_ar,
                strength=m.product.strength,
                dosage_form=m.product.dosage_form,
                ingredients=list(m.product.ingredients),
                source_reference=m.product.source_reference,
                score=m.score,
                confident=m.confident,
            )
            for m in matches
        ],
    )
