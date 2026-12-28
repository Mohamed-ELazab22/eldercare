"""Running, deciding and using safety checks (FR-039, FR-041–FR-044, FR-046; M5 points
A, B, I, J).

The router has already run the access policy (doctor, active relationship, `medications`
scope). What is compared (FR-039): the patient's active doctor-managed medications from
every doctor, and the personal reminders the patient shares (minimum fields, NFR-009).
Private reminders are never read here. The patient's recorded allergies are compared
with the proposed medicine when the doctor also has the `medical_records` scope
(ADR-034, allergies.py); otherwise the check says they were not checked.

A check is used once, to save a new medication or to link an unmapped one (point J).
Using it is refused (409 safety_check_stale) unless it belongs to the same doctor,
patient, product or confirmed ingredients (and medication, for a link), was decided
"proceeded", is less than CHECK_VALID_MINUTES old, and the compared medications have not
changed since (point I).
Nothing here ever blocks a medication because of a finding (FR-046): the doctor decides.

A medicine not in the catalog (ADR-036) is checked with the ingredients the doctor
confirmed from the ingredient list; without them it is free text and `incomplete`. A
confirmed medication is later compared by its confirmed ingredients, and the compared
entry says who confirmed them and when.
"""

import hashlib
import json
import uuid
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.adapters.llm import LlmAdapter
from app.core import audit, clock
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.medications.common import patient_today, provider_names
from app.modules.medications.models import (
    DoctorMedication,
    DoctorMedicationIngredient,
    MappingStatus,
    MedicationStatus,
    PersonalReminder,
)
from app.modules.medications.schemas import medication_state
from app.modules.safety import ai_warnings, allergies, ingredient_list
from app.modules.safety import products as catalog_products
from app.modules.safety.engine import Medicine, run_check
from app.modules.safety.importing import (
    BRAND_LIST_SOURCE,
    DDINTER_PAGES_SOURCE,
    DDINTER_SOURCE,
)
from app.modules.safety.models import (
    SEVERITY_RANK,
    CheckKind,
    DataSource,
    Decision,
    Ingredient,
    InteractionKind,
    InteractionPair,
    InteractionSubject,
    SafetyCheck,
    SafetyCheckFinding,
    Severity,
)
from app.modules.safety.schemas import CheckCreate, CheckOut, DecisionCreate, FindingOut

CHECK_VALID_MINUTES = 30
NOT_IMPORTED = "not imported"


# --- running a check -------------------------------------------------------------------


def run_safety_check(
    db: Session,
    doctor: User,
    patient_id: uuid.UUID,
    data: CheckCreate,
    warning_llm: LlmAdapter | None = None,
) -> CheckOut:
    """`warning_llm` is set only when the AI warning is switched on (FR-045a)."""
    target = None
    if data.medication_id is not None:
        target = _linkable_medication(db, doctor, patient_id, data.medication_id)

    confirmed_ids = None
    if data.catalog_product_id is not None:
        product = catalog_products.active_product(db, data.catalog_product_id)
        proposed = Medicine(
            ref={"kind": "catalog_product", **catalog_products.minimum_ref(product)},
            ingredients=product.ingredients,
        )
    elif data.ingredient_ids is not None:
        rows = ingredient_list.confirmed(db, data.ingredient_ids)
        confirmed_ids = [row.id for row in rows]
        proposed = Medicine(
            ref=_confirmed_ref(data.entered_name, rows, data.ingredients_origin),
            ingredients=tuple(catalog_products.ingredient_info(row) for row in rows),
        )
    else:
        proposed = Medicine(ref={"kind": "free_text", "name": data.entered_name}, ingredients=())

    compared = compared_medicines(db, patient_id, exclude_medication=target)
    allergy = allergies.allergy_inputs(db, doctor, patient_id)
    versions = source_versions(db)
    lookup = _pair_lookup(db, proposed, [medicine for medicine, _key in compared])
    classes = _class_lookup(db, proposed, [medicine for medicine, _key in compared])
    result = run_check(
        proposed,
        [medicine for medicine, _key in compared],
        lookup,
        versions[DDINTER_SOURCE],
        versions[BRAND_LIST_SOURCE],
        allergies=allergy.allergies,
        allergies_available=allergy.available,
        version_of=lookup.version,
        classes_of=classes,
    )

    check = SafetyCheck(
        patient_id=patient_id,
        doctor_id=doctor.id,
        kind=CheckKind.LINK_PRODUCT if target else CheckKind.NEW_MEDICATION,
        target_medication_id=target.id if target else None,
        proposed_product_id=data.catalog_product_id,
        proposed_entered_name=data.entered_name,
        proposed_ingredient_ids=confirmed_ids,
        proposed_ingredients_origin=data.ingredients_origin if confirmed_ids else None,
        compared=[medicine.ref for medicine, _key in compared],
        compared_fingerprint=fingerprint(
            [key for _medicine, key in compared] + allergy.fingerprint_keys
        ),
        status=result.status,
        has_coverage_gaps=bool(result.gaps),
        coverage_gaps=result.gaps,
        # After the status is set, and stored apart from findings and gaps (ADR-027).
        ai_warnings=ai_warnings.warnings_for(warning_llm, result.gaps),
        source_versions=versions,
        created_at=clock.now(),  # set here so valid_until is known before a refresh
    )
    db.add(check)
    db.flush()
    for finding in result.findings:
        db.add(
            SafetyCheckFinding(
                check_id=check.id,
                finding_type=finding.finding_type,
                proposed_ingredient=finding.proposed_ingredient,
                existing_ingredient=finding.existing_ingredient,
                existing_medication_ref=finding.existing_medication_ref,
                severity=finding.severity,
                source=finding.source,
                source_version=finding.source_version,
                drug_class=finding.drug_class,
            )
        )
    # One row covers reading the other doctors' medications for the check (BR-015): it
    # is committed with the check, so without it nothing is returned.
    _audit(db, doctor, "safety_check.run", check)
    if allergy.available:
        allergies.audit_read(db, doctor, patient_id)
    db.commit()
    return to_out(db, check, proposed.ref)


def compared_medicines(
    db: Session, patient_id: uuid.UUID, exclude_medication: DoctorMedication | None = None
) -> list[tuple[Medicine, list[str]]]:
    """What the check compares against, each with its fingerprint key."""
    today = patient_today(db, patient_id)
    medications = [
        row
        for row in db.scalars(
            select(DoctorMedication)
            .where(
                DoctorMedication.patient_id == patient_id,
                DoctorMedication.status == MedicationStatus.ACTIVE,
            )
            .order_by(DoctorMedication.created_at, DoctorMedication.id)
        )
        if medication_state(row.status, row.end_date, today) == "active"
        and (exclude_medication is None or row.id != exclude_medication.id)
    ]
    reminders = list(
        db.scalars(
            select(PersonalReminder)
            .where(
                PersonalReminder.patient_id == patient_id,
                PersonalReminder.is_deleted.is_(False),
                PersonalReminder.shared_with_doctors.is_(True),
            )
            .order_by(PersonalReminder.created_at, PersonalReminder.id)
        )
    )
    product_ids = {row.catalog_product_id for row in [*medications, *reminders]} - {None}
    products = catalog_products.load(db, product_ids)
    confirmed = confirmed_ingredients(db, [row.id for row in medications])
    names = provider_names(
        db,
        {row.doctor_id for row in medications}
        | {row.ingredients_confirmed_by for row in medications if row.ingredients_confirmed_by},
    )

    compared = []
    for row in medications:
        product = products.get(row.catalog_product_id)
        ref = {
            "kind": "doctor_medication",
            "id": str(row.id),
            "name": row.entered_name,
            "dosage": row.dosage,
            "status": row.status,
            "prescriber": names.get(row.doctor_id, ""),
            **_product_fields(product),
        }
        ingredients = product.ingredients if product else ()
        key = ["m", str(row.id), str(row.catalog_product_id or "")]
        if row.id in confirmed:
            rows = confirmed[row.id]
            ingredients = tuple(catalog_products.ingredient_info(i) for i in rows)
            ref["ingredients"] = [i.name for i in rows]
            ref["ingredients_confirmed_by"] = names.get(row.ingredients_confirmed_by, "")
            ref["ingredients_confirmed_at"] = row.ingredients_confirmed_at.isoformat()
            key.append(",".join(sorted(str(i.id) for i in rows)))
        medicine = Medicine(ref=ref, ingredients=ingredients)
        compared.append((medicine, key))
    for row in reminders:
        product = products.get(row.catalog_product_id)
        ref = {
            "kind": "personal_reminder",
            "id": str(row.id),
            "name": row.medication_name,
            "verification": "patient_reported_unverified",
            **_product_fields(product),
        }
        medicine = Medicine(
            ref=ref,
            ingredients=product.ingredients if product else (),
            gap_reason="unlinked_shared_reminder",
        )
        compared.append((medicine, ["r", str(row.id), str(row.catalog_product_id or "")]))
    return compared


def confirmed_ingredients(
    db: Session, medication_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[Ingredient]]:
    """The doctor-confirmed ingredients of these medications (ADR-036), by name."""
    found: dict[uuid.UUID, list[Ingredient]] = {}
    if not medication_ids:
        return found
    rows = db.execute(
        select(DoctorMedicationIngredient.medication_id, Ingredient)
        .join(Ingredient, Ingredient.id == DoctorMedicationIngredient.ingredient_id)
        .where(DoctorMedicationIngredient.medication_id.in_(medication_ids))
        .order_by(Ingredient.name)
    ).all()
    for medication_id, ingredient in rows:
        found.setdefault(medication_id, []).append(ingredient)
    return found


def _confirmed_ref(name: str, rows: list[Ingredient], origin: str) -> dict:
    return {
        "kind": "confirmed_ingredients",
        "name": name,
        "ingredients": [row.name for row in rows],
        "ingredients_origin": origin,
    }


def _product_fields(product) -> dict:
    if product is None:
        return {"product_code": None, "ingredients": []}
    return {
        "product_code": product.product_code,
        "product_name": product.display_name,
        "ingredients": [i.name for i in product.ingredients],
    }


def fingerprint(keys: list[list[str]]) -> str:
    """Changes when a compared medication is added, removed, or linked to another product,
    and when an allergy is recorded or its allergen edited, or the `medical_records` scope
    is given or taken back (ADR-034)."""
    return hashlib.sha256(json.dumps(sorted(keys)).encode()).hexdigest()


def source_versions(db: Session) -> dict[str, str]:
    rows = dict(db.execute(select(DataSource.name, DataSource.version)).all())
    versions = {
        DDINTER_SOURCE: rows.get(DDINTER_SOURCE, NOT_IMPORTED),
        BRAND_LIST_SOURCE: rows.get(BRAND_LIST_SOURCE, NOT_IMPORTED),
    }
    if DDINTER_PAGES_SOURCE in rows:  # ADR-035: only once the drug pages are imported
        versions[DDINTER_PAGES_SOURCE] = rows[DDINTER_PAGES_SOURCE]
    return versions


class PairLookup:
    """The interactions found between the proposed medicine and the compared ones.
    Called with two ingredient ids it gives the severity (or None); `version` gives the
    source version of the row that severity came from (a DDInter page row or file row)."""

    def __init__(self, found: dict[frozenset, tuple[str, str]]):
        self._found = found

    def __call__(self, a, b) -> str | None:
        hit = self._found.get(frozenset((a, b)))
        return hit[0] if hit else None

    def version(self, a, b) -> str | None:
        hit = self._found.get(frozenset((a, b)))
        return hit[1] if hit else None


def _pair_lookup(db: Session, proposed: Medicine, compared: list[Medicine]) -> PairLookup:
    mine = {i.id for i in proposed.ingredients}
    theirs = {i.id for medicine in compared for i in medicine.ingredients}
    found: dict[frozenset, tuple[str, str]] = {}
    if mine and theirs:
        # Every source's drug-drug rows (M10): when sources disagree the most severe level
        # wins. "no_interaction" is never a finding, so it is left out here.
        rows = db.execute(
            select(
                InteractionPair.ingredient_a_id,
                InteractionPair.ingredient_b_id,
                InteractionPair.severity,
                InteractionPair.source_version,
            ).where(
                InteractionPair.kind == InteractionKind.DRUG_DRUG,
                InteractionPair.severity != Severity.NO_INTERACTION,
                or_(
                    InteractionPair.ingredient_a_id.in_(mine)
                    & InteractionPair.ingredient_b_id.in_(theirs),
                    InteractionPair.ingredient_b_id.in_(mine)
                    & InteractionPair.ingredient_a_id.in_(theirs),
                ),
            )
        )
        for a, b, severity, version in rows:
            key = frozenset((a, b))
            if (
                key not in found
                or SEVERITY_RANK[Severity(severity)] > SEVERITY_RANK[Severity(found[key][0])]
            ):
                found[key] = (severity, version)
    return PairLookup(found)


def _class_lookup(db: Session, proposed: Medicine, compared: list[Medicine]):
    """Each ingredient's DDInter duplication classes, from the drug pages (rule 1a)."""
    ids = {i.id for m in [proposed, *compared] for i in m.ingredients}
    found: dict = {}
    if ids:
        rows = db.execute(
            select(
                InteractionPair.ingredient_a_id,
                InteractionSubject.name,
                InteractionPair.source_version,
            )
            .join(InteractionSubject, InteractionSubject.id == InteractionPair.subject_b_id)
            .where(
                InteractionPair.kind == InteractionKind.DUPLICATION,
                InteractionPair.ingredient_a_id.in_(ids),
            )
        ).all()
        for ingredient_id, name, version in rows:
            found.setdefault(ingredient_id, {})[name] = version
    return lambda ingredient_id: found.get(ingredient_id, {})


def _linkable_medication(
    db: Session, doctor: User, patient_id: uuid.UUID, medication_id: uuid.UUID
) -> DoctorMedication:
    """An active, unmapped medication of this patient that this doctor prescribed."""
    from app.modules.medications.doctor_medications import own_active_medication

    entry = own_active_medication(db, doctor, patient_id, medication_id)
    if entry.catalog_product_id is not None:
        raise ApiError(
            409, "medication_already_linked", "This medication is already linked to a product."
        )
    if entry.mapping_status != MappingStatus.UNMAPPED:
        # ADR-036: a medication with confirmed ingredients is not linked to a product here.
        raise ApiError(
            409,
            "medication_ingredients_confirmed",
            "This medication's ingredients were confirmed by a doctor; it cannot be linked.",
        )
    return entry


# --- reading and deciding -------------------------------------------------------------


def _own_check(
    db: Session, doctor: User, patient_id: uuid.UUID, check_id: uuid.UUID, lock: bool = False
) -> SafetyCheck:
    """Another doctor's check, or another patient's, looks like a missing one (404)."""
    query = select(SafetyCheck).where(
        SafetyCheck.id == check_id,
        SafetyCheck.patient_id == patient_id,
        SafetyCheck.doctor_id == doctor.id,
    )
    check = db.scalar(query.with_for_update() if lock else query)
    if check is None:
        raise ApiError(404, "safety_check_not_found", "This safety check was not found.")
    return check


def get_check(db: Session, doctor: User, patient_id: uuid.UUID, check_id: uuid.UUID) -> CheckOut:
    check = _own_check(db, doctor, patient_id, check_id)
    return to_out(db, check)


def decide(
    db: Session, doctor: User, patient_id: uuid.UUID, check_id: uuid.UUID, data: DecisionCreate
) -> CheckOut:
    """Record proceed / modify / cancel (FR-043). Final: a second decision is refused."""
    check = _own_check(db, doctor, patient_id, check_id, lock=True)
    if check.decision != Decision.PENDING:
        raise ApiError(409, "safety_check_decided", "A decision was already recorded.")
    if data.decision == Decision.PROCEEDED and _has_major(db, check) and not data.reason:
        raise ApiError(
            422,
            "reason_required",
            "Give a short reason to proceed with a Major interaction or an allergy.",
        )
    check.decision = data.decision
    check.decision_reason = data.reason
    check.decided_at = clock.now()
    _audit(db, doctor, "safety_check.decided", check)
    db.commit()
    return to_out(db, check)


# --- using a check to save or link a medication ----------------------------------------


def use_check(
    db: Session,
    doctor: User,
    patient_id: uuid.UUID,
    check_id: uuid.UUID,
    *,
    product_id: uuid.UUID | None,
    entered_name: str | None,
    ingredient_ids: list[uuid.UUID] | None = None,
    target: DoctorMedication | None = None,
) -> SafetyCheck:
    """Lock the check, verify it may be used for this save (point I) and mark it used.
    The caller commits it together with the medication."""
    check = db.scalar(
        select(SafetyCheck)
        .where(SafetyCheck.id == check_id, SafetyCheck.patient_id == patient_id)
        .with_for_update()
    )
    if check is None or check.doctor_id != doctor.id:
        raise ApiError(404, "safety_check_not_found", "This safety check was not found.")

    expected_kind = CheckKind.LINK_PRODUCT if target else CheckKind.NEW_MEDICATION
    same_ingredients = set(check.proposed_ingredient_ids or ()) == set(ingredient_ids or ())
    same_medicine = (
        check.proposed_product_id == product_id
        and (product_id is not None or check.proposed_entered_name == entered_name)
        and same_ingredients
    )
    problems = [
        (check.kind != expected_kind or (target and check.target_medication_id != target.id)),
        not same_medicine,
        check.decision != Decision.PROCEEDED,
        check.used_at is not None,
        clock.now() > valid_until(check),
    ]
    if not any(problems):
        current = compared_medicines(db, patient_id, exclude_medication=target)
        keys = [key for _m, key in current]
        keys += allergies.allergy_inputs(db, doctor, patient_id).fingerprint_keys
        problems.append(fingerprint(keys) != check.compared_fingerprint)
    if any(problems):
        raise ApiError(
            409,
            "safety_check_stale",
            "Run the safety check again: this one cannot be used for this medication.",
        )
    check.used_at = clock.now()
    return check


def valid_until(check: SafetyCheck) -> datetime:
    return check.created_at + timedelta(minutes=CHECK_VALID_MINUTES)


# --- output -----------------------------------------------------------------------------


def _findings(db: Session, check: SafetyCheck) -> list[SafetyCheckFinding]:
    return list(
        db.scalars(
            select(SafetyCheckFinding)
            .where(SafetyCheckFinding.check_id == check.id)
            .order_by(SafetyCheckFinding.id)
        )
    )


def _has_major(db: Session, check: SafetyCheck) -> bool:
    return any(f.severity == "major" for f in _findings(db, check))


_SEVERITY_ORDER = {"major": 0, "moderate": 1, "minor": 2, "unknown": 3, None: 4}


def to_out(db: Session, check: SafetyCheck, proposed_ref: dict | None = None) -> CheckOut:
    findings = sorted(
        _findings(db, check),
        key=lambda f: (_SEVERITY_ORDER[f.severity], f.proposed_ingredient, f.existing_ingredient),
    )
    if proposed_ref is None:
        if check.proposed_product_id is not None:
            product = catalog_products.load(db, {check.proposed_product_id})[
                check.proposed_product_id
            ]
            proposed_ref = {"kind": "catalog_product", **catalog_products.minimum_ref(product)}
        elif check.proposed_ingredient_ids:
            rows = list(
                db.scalars(
                    select(Ingredient)
                    .where(Ingredient.id.in_(check.proposed_ingredient_ids))
                    .order_by(Ingredient.name)
                )
            )
            proposed_ref = _confirmed_ref(
                check.proposed_entered_name, rows, check.proposed_ingredients_origin
            )
        else:
            proposed_ref = {"kind": "free_text", "name": check.proposed_entered_name}
    return CheckOut(
        id=check.id,
        patient_id=check.patient_id,
        kind=check.kind,
        target_medication_id=check.target_medication_id,
        proposed=proposed_ref,
        compared=check.compared,
        status=check.status,
        has_coverage_gaps=check.has_coverage_gaps,
        findings=[
            FindingOut(
                finding_type=f.finding_type,
                proposed_ingredient=f.proposed_ingredient,
                existing_ingredient=f.existing_ingredient,
                existing_medication=f.existing_medication_ref,
                severity=f.severity,
                source=f.source,
                source_version=f.source_version,
                drug_class=f.drug_class,
            )
            for f in findings
        ],
        coverage_gaps=check.coverage_gaps,
        ai_warnings=check.ai_warnings,
        reason_required=any(f.severity == "major" for f in findings),
        source_versions=check.source_versions,
        decision=check.decision,
        decision_reason=check.decision_reason,
        created_at=check.created_at,
        decided_at=check.decided_at,
        used_at=check.used_at,
        valid_until=valid_until(check),
    )


def _audit(db: Session, doctor: User, action: str, check: SafetyCheck) -> None:
    audit.record(
        db,
        actor_id=doctor.id,
        action=action,
        resource_type="safety_checks",
        resource_id=check.id,
        details={"patient_id": str(check.patient_id)},
    )
