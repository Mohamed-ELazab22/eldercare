"""Doctor-managed medications (FR-027, FR-028; BR-005, BR-016).

The router has already run the access policy (doctor role, active relationship, the
`medications` scope) before anything here is called. What is left:
- only the prescribing doctor edits or stops a medication (BR-016);
- a stopped medication cannot be edited or stopped again (409); the doctor prescribes it
  again instead;
- every change also updates the schedule versions in the same transaction;
- a new medication, and the one-time link of an unmapped one to a catalog product, use a
  safety check (FR-039, M5 decision 9 and point I). Dose, instruction and schedule edits
  do not change the ingredients and need no check (point J).
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.access import deny
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.medications.common import (
    audit_change,
    audit_read,
    ensure_end_not_past,
    patient_today,
    provider_names,
)
from app.modules.medications.models import (
    DoctorMedication,
    DoctorMedicationIngredient,
    MappingStatus,
    MedicationStatus,
)
from app.modules.medications.schemas import (
    ConfirmedIngredients,
    MedicationCreate,
    MedicationLink,
    MedicationList,
    MedicationOut,
    MedicationStop,
    MedicationUpdate,
    PersonOut,
    medication_state,
)
from app.modules.safety import checks
from app.modules.safety import products as catalog_products
from app.modules.scheduling.models import SourceType
from app.modules.scheduling.schemas import Schedule
from app.modules.scheduling.versions import (
    close_version,
    patient_timezone,
    replace_version,
    start_first_version,
)

SOURCE = SourceType.DOCTOR_MEDICATION


def to_out(db: Session, rows: Sequence[DoctorMedication]) -> list[MedicationOut]:
    if not rows:
        return []
    names = provider_names(
        db,
        {row.doctor_id for row in rows}
        | {row.ingredients_confirmed_by for row in rows if row.ingredients_confirmed_by},
    )
    products = catalog_products.load(db, {row.catalog_product_id for row in rows} - {None})
    confirmed = checks.confirmed_ingredients(
        db, [row.id for row in rows if row.mapping_status == MappingStatus.CONFIRMED]
    )
    today = patient_today(db, rows[0].patient_id)  # all rows belong to one patient
    return [
        MedicationOut(
            id=row.id,
            patient_id=row.patient_id,
            prescriber=PersonOut(user_id=row.doctor_id, full_name=names[row.doctor_id]),
            entered_name=row.entered_name,
            mapping_status=row.mapping_status,
            catalog_product=(
                catalog_products.catalog_item(products[row.catalog_product_id])
                if row.catalog_product_id
                else None
            ),
            confirmed_ingredients=(
                ConfirmedIngredients(
                    ingredients=[i.name for i in confirmed.get(row.id, [])],
                    confirmed_by=PersonOut(
                        user_id=row.ingredients_confirmed_by,
                        full_name=names[row.ingredients_confirmed_by],
                    ),
                    confirmed_at=row.ingredients_confirmed_at,
                    origin=row.ingredients_origin,
                )
                if row.mapping_status == MappingStatus.CONFIRMED
                else None
            ),
            safety_check_id=row.safety_check_id,
            dosage=row.dosage,
            instructions=row.instructions,
            schedule=Schedule.model_validate(row.schedule),
            status=row.status,
            state=medication_state(row.status, row.end_date, today),
            stopped_at=row.stopped_at,
            stopped_reason=row.stopped_reason,
            version=row.version,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


def list_medications(db: Session, user: User, patient_id: uuid.UUID) -> MedicationList:
    """All of the patient's doctor-managed medications from every doctor, active ones
    first, newest first (SRS 6.3: doctors see active and stopped ones)."""
    active_first = case((DoctorMedication.status == MedicationStatus.ACTIVE, 0), else_=1)
    rows = db.scalars(
        select(DoctorMedication)
        .where(DoctorMedication.patient_id == patient_id)
        .order_by(active_first, DoctorMedication.created_at.desc(), DoctorMedication.id)
    ).all()
    result = MedicationList(items=to_out(db, rows))
    audit_read(db, user, patient_id, "medications")
    return result


def add_medication(
    db: Session, user: User, patient_id: uuid.UUID, data: MedicationCreate
) -> MedicationOut:
    ensure_end_not_past(db, patient_id, data.schedule)
    name = data.entered_name
    if data.catalog_product_id is not None:
        product = catalog_products.active_product(db, data.catalog_product_id)
        name = name or product.display_name
    check = checks.use_check(
        db,
        user,
        patient_id,
        data.safety_check_id,
        product_id=data.catalog_product_id,
        entered_name=None if data.catalog_product_id else data.entered_name,
        ingredient_ids=data.ingredient_ids,
    )
    now = clock.now()
    if data.catalog_product_id:
        status = MappingStatus.MAPPED
    elif data.ingredient_ids:
        status = MappingStatus.CONFIRMED
    else:
        status = MappingStatus.UNMAPPED
    entry = DoctorMedication(
        patient_id=patient_id,
        doctor_id=user.id,
        entered_name=name,
        catalog_product_id=data.catalog_product_id,
        mapping_status=status,
        safety_check_id=check.id,
        dosage=data.dosage,
        instructions=data.instructions,
        schedule=data.schedule.stored(),
        start_date=data.schedule.start_date,
        end_date=data.schedule.end_date,
    )
    if status == MappingStatus.CONFIRMED:
        # ADR-036: the doctor confirmed these ingredients when running the check with them.
        entry.ingredients_confirmed_by = user.id
        entry.ingredients_confirmed_at = check.created_at
        entry.ingredients_origin = check.proposed_ingredients_origin
    db.add(entry)
    db.flush()  # creates the id
    if status == MappingStatus.CONFIRMED:
        _save_confirmed_ingredients(db, user, entry, check.proposed_ingredient_ids)
    start_first_version(db, SOURCE, entry.id, data.schedule, patient_timezone(db, patient_id), now)
    audit_change(db, user, "medication.created", entry)
    db.commit()
    return to_out(db, [entry])[0]


def _save_confirmed_ingredients(
    db: Session, user: User, entry: DoctorMedication, ingredient_ids: list[uuid.UUID]
) -> None:
    """The confirmed ingredients belong to this medication only (never to the catalog);
    the audit row records who confirmed them, when, and from what (ids only)."""
    for ingredient_id in ingredient_ids:
        db.add(DoctorMedicationIngredient(medication_id=entry.id, ingredient_id=ingredient_id))
    audit.record(
        db,
        actor_id=user.id,
        action="medication.ingredients_confirmed",
        resource_type=entry.__tablename__,
        resource_id=entry.id,
        details={
            "patient_id": str(entry.patient_id),
            "origin": entry.ingredients_origin,
            "ingredient_ids": [str(i) for i in ingredient_ids],
        },
    )


def own_active_medication(
    db: Session, user: User, patient_id: uuid.UUID, medication_id: uuid.UUID
) -> DoctorMedication:
    """Lock and return a medication of this patient that `user` prescribed and that is
    still active. Another patient's medication looks like a missing one (404)."""
    entry = db.scalar(
        select(DoctorMedication)
        .where(DoctorMedication.id == medication_id, DoctorMedication.patient_id == patient_id)
        .with_for_update()
    )
    if entry is None:
        raise ApiError(404, "medication_not_found", "This medication was not found.")
    if entry.doctor_id != user.id:
        raise deny(
            user,
            "not_prescriber",
            resource_type="doctor_medications",
            resource_id=entry.id,
            details={"operation": "write", "patient_id": str(patient_id)},
            code="not_prescriber",
            message="Only the doctor who prescribed this medication can change it.",
        )
    if entry.status == MedicationStatus.STOPPED:
        raise ApiError(
            409,
            "medication_stopped",
            "This medication has been stopped. Prescribe it again to restart it.",
        )
    return entry


def edit_medication(
    db: Session,
    user: User,
    patient_id: uuid.UUID,
    medication_id: uuid.UUID,
    data: MedicationUpdate,
) -> MedicationOut:
    entry = own_active_medication(db, user, patient_id, medication_id)
    changes = data.model_dump(include=data.model_fields_set, exclude={"schedule"})
    for field, value in changes.items():
        setattr(entry, field, value)

    if data.schedule is not None and data.schedule.stored() != entry.schedule:
        ensure_end_not_past(db, patient_id, data.schedule)
        entry.version = replace_version(
            db,
            SOURCE,
            entry.id,
            data.schedule,
            patient_timezone(db, patient_id),
            clock.now(),
        )
        entry.schedule = data.schedule.stored()
        entry.start_date = data.schedule.start_date
        entry.end_date = data.schedule.end_date

    audit_change(db, user, "medication.updated", entry)
    db.commit()
    db.refresh(entry)  # updated_at is set by the database
    return to_out(db, [entry])[0]


def link_product(
    db: Session,
    user: User,
    patient_id: uuid.UUID,
    medication_id: uuid.UUID,
    data: MedicationLink,
) -> MedicationOut:
    """Link an unmapped medication to a catalog product, once, by its prescriber, with a
    safety check run for this medication (M5 decision 9). The typed name is kept."""
    entry = own_active_medication(db, user, patient_id, medication_id)
    if entry.catalog_product_id is not None:
        raise ApiError(
            409, "medication_already_linked", "This medication is already linked to a product."
        )
    catalog_products.active_product(db, data.catalog_product_id)
    check = checks.use_check(
        db,
        user,
        patient_id,
        data.safety_check_id,
        product_id=data.catalog_product_id,
        entered_name=None,
        target=entry,
    )
    entry.catalog_product_id = data.catalog_product_id
    entry.mapping_status = MappingStatus.MAPPED
    entry.safety_check_id = check.id
    audit_change(db, user, "medication.product_linked", entry)
    db.commit()
    db.refresh(entry)
    return to_out(db, [entry])[0]


def stop_medication(
    db: Session,
    user: User,
    patient_id: uuid.UUID,
    medication_id: uuid.UUID,
    data: MedicationStop,
) -> MedicationOut:
    """No occurrences after this moment; answers already given are kept (SRS 6.5)."""
    entry = own_active_medication(db, user, patient_id, medication_id)
    now = clock.now()
    entry.status = MedicationStatus.STOPPED
    entry.stopped_at = now
    entry.stopped_reason = data.reason
    close_version(db, SOURCE, entry.id, now)
    audit_change(db, user, "medication.stopped", entry)
    db.commit()
    db.refresh(entry)
    return to_out(db, [entry])[0]
