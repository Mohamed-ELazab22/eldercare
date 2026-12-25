"""The patient's recorded allergies, for the safety check (ADR-034).

Allergies are recorded by doctors (FR-021) and belong to the `medical_records` scope.
The check reads them only when the doctor has that scope (access.has_scope); otherwise
it says that allergies were not checked, without revealing whether there are any.

Matching is by name only. The allergen and every catalog ingredient name get the same
normalisation the catalog search uses (normalize.normalize: case, Arabic letter forms,
digits, dose words), and the same synonym list (normalize.SYNONYMS, for example aspirin
and acetylsalicylic acid). An allergen that names no catalog ingredient is not matched:
the check lists it as a gap to review manually and never treats it as "no allergy".

Not done (recorded limitation): no cross-reactivity between related medicines (an
allergy to penicillin says nothing here about amoxicillin or a cephalosporin), no drug
classes, no brand names as allergens, no misspellings.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import access, audit
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.records.models import Allergy
from app.modules.safety.engine import AllergyInfo
from app.modules.safety.models import Ingredient
from app.modules.safety.normalize import SYNONYMS, normalize


@dataclass(frozen=True)
class AllergyInputs:
    available: bool  # False: the doctor has no `medical_records` scope
    allergies: tuple[AllergyInfo, ...]
    fingerprint_keys: list[list[str]]


def _key(text: str) -> str:
    return normalize(text).name


def build_index(rows) -> dict[str, set[uuid.UUID]]:
    """Normalised name -> ingredient ids, from (id, name) rows, with each synonym
    pointing to the same ingredients as the name it stands for (both ways)."""
    index: dict[str, set[uuid.UUID]] = {}
    for ingredient_id, name in rows:
        index.setdefault(_key(name), set()).add(ingredient_id)
    for other, canonical in SYNONYMS.items():
        other_key, canonical_key = _key(other), _key(canonical)
        both = index.get(other_key, set()) | index.get(canonical_key, set())
        if both:
            index[other_key] = index[canonical_key] = both
    return index


def ingredient_index(db: Session) -> dict[str, set[uuid.UUID]]:
    """Every catalog ingredient (see build_index)."""
    return build_index(db.execute(select(Ingredient.id, Ingredient.name)))


def match(allergen: str, index: dict[str, set[uuid.UUID]]) -> frozenset:
    key = _key(allergen)
    return frozenset(index.get(key, set())) if key else frozenset()


def allergy_inputs(db: Session, doctor: User, patient_id: uuid.UUID) -> AllergyInputs:
    """What the check needs about allergies. Reads nothing without the scope."""
    if not access.has_scope(db, patient_id, doctor.id, Scope.MEDICAL_RECORDS):
        return AllergyInputs(False, (), [["a", "not_shared"]])
    rows = list(
        db.scalars(
            select(Allergy)
            .where(Allergy.patient_id == patient_id)
            .order_by(Allergy.created_at, Allergy.id)
        )
    )
    index = ingredient_index(db) if rows else {}
    allergies = tuple(
        AllergyInfo(
            ref={
                "kind": "allergy",
                "id": str(row.id),
                "allergen": row.allergen,
                "severity": row.severity,
            },
            allergen=row.allergen,
            ingredient_ids=match(row.allergen, index),
        )
        for row in rows
    )
    keys = [["a", str(row.id), row.allergen] for row in rows] or [["a", "none"]]
    return AllergyInputs(True, allergies, keys)


def audit_read(db: Session, doctor: User, patient_id: uuid.UUID) -> None:
    """The check read the allergies section: logged like any record read (BR-015). The
    caller commits it with the check."""
    audit.record(
        db,
        actor_id=doctor.id,
        action="record.viewed",
        resource_type="patient",
        resource_id=patient_id,
        details={"section": "allergies", "via": "safety_check"},
    )
