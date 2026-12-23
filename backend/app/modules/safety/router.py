"""/catalog/search (FR-038) and the safety-check endpoints (FR-039–FR-044).

The catalog holds no patient data: any doctor (choosing a medicine) or patient (linking
a personal reminder, M5 decision 10) may search it. Physiotherapists have no use for it.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.access import patient_access, require_roles
from app.core.database import get_db
from app.core.roles import Role
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.safety import catalog, checks
from app.modules.safety.schemas import (
    CatalogMatch,
    CatalogSearchResult,
    CheckCreate,
    CheckOut,
    DecisionCreate,
)

Db = Annotated[Session, Depends(get_db)]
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


# --- safety checks on one patient (FR-039–FR-044) ---------------------------------------
# Only a doctor with an active relationship and the medications scope. `user` stays
# before `patient_id` so the role is checked first.

checks_router = APIRouter(prefix="/patients/{patient_id}/safety-checks", tags=["safety check"])


@checks_router.post("", status_code=201)
def run_check(user: Doctor, patient_id: WriteMedications, body: CheckCreate, db: Db) -> CheckOut:
    """Compare a proposed medicine with the patient's active medications from every doctor
    and the reminders the patient shares. Findings come only from the DDInter
    downloadable dataset and the catalog; pairs the data does not cover are listed as
    gaps ("review manually"), never as "no findings". Nothing is blocked (FR-046)."""
    return checks.run_safety_check(db, user, patient_id, body)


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
