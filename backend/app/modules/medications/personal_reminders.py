"""Personal medication reminders (FR-029, FR-030; BR-006).

A personal reminder belongs to the patient alone: no doctor creates or changes one.
Deleting only marks it deleted (soft delete), so its adherence history stays. Doctors with
the `medications` scope see a reminder only while the patient shares it, and always
labelled "patient-reported, unverified".
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.medications.common import audit_change, audit_read, ensure_end_not_past
from app.modules.medications.models import PersonalReminder
from app.modules.medications.schemas import (
    ReminderCreate,
    ReminderList,
    ReminderOut,
    ReminderUpdate,
)
from app.modules.safety import products as catalog_products
from app.modules.scheduling.models import SourceType
from app.modules.scheduling.schemas import Schedule
from app.modules.scheduling.versions import (
    close_version,
    patient_timezone,
    replace_version,
    start_first_version,
)

SOURCE = SourceType.PERSONAL_REMINDER


def to_out(db: Session, rows: Sequence[PersonalReminder]) -> list[ReminderOut]:
    products = catalog_products.load(db, {row.catalog_product_id for row in rows} - {None})
    return [
        ReminderOut(
            id=row.id,
            patient_id=row.patient_id,
            medication_name=row.medication_name,
            catalog_product=(
                catalog_products.catalog_item(products[row.catalog_product_id])
                if row.catalog_product_id
                else None
            ),
            dosage_note=row.dosage_note,
            schedule=Schedule.model_validate(row.schedule),
            shared_with_doctors=row.shared_with_doctors,
            version=row.version,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


def _listed(db: Session, patient_id: uuid.UUID, shared_only: bool) -> list[PersonalReminder]:
    conditions = [PersonalReminder.patient_id == patient_id, PersonalReminder.is_deleted.is_(False)]
    if shared_only:
        conditions.append(PersonalReminder.shared_with_doctors.is_(True))
    query = select(PersonalReminder).where(*conditions)
    return list(db.scalars(query.order_by(PersonalReminder.created_at.desc(), PersonalReminder.id)))


def list_own_reminders(db: Session, patient: User) -> ReminderList:
    return ReminderList(items=to_out(db, _listed(db, patient.id, shared_only=False)))


def list_shared_reminders(db: Session, doctor: User, patient_id: uuid.UUID) -> ReminderList:
    """What a doctor with the medications scope sees: shared, not deleted."""
    result = ReminderList(items=to_out(db, _listed(db, patient_id, shared_only=True)))
    audit_read(db, doctor, patient_id, "personal_reminders")
    return result


def add_reminder(db: Session, patient: User, data: ReminderCreate) -> ReminderOut:
    ensure_end_not_past(db, patient.id, data.schedule)
    if data.catalog_product_id is not None:
        catalog_products.active_product(db, data.catalog_product_id)
    entry = PersonalReminder(
        patient_id=patient.id,
        medication_name=data.medication_name,
        catalog_product_id=data.catalog_product_id,
        dosage_note=data.dosage_note,
        schedule=data.schedule.stored(),
        shared_with_doctors=data.shared_with_doctors,
    )
    db.add(entry)
    db.flush()
    start_first_version(
        db, SOURCE, entry.id, data.schedule, patient_timezone(db, patient.id), clock.now()
    )
    audit_change(db, patient, "personal_reminder.created", entry)
    if data.shared_with_doctors:
        audit_change(db, patient, "personal_reminder.shared", entry)
    if data.catalog_product_id is not None:
        audit_change(db, patient, "personal_reminder.product_linked", entry)
    db.commit()
    return to_out(db, [entry])[0]


def _own_reminder(db: Session, patient: User, reminder_id: uuid.UUID) -> PersonalReminder:
    """Lock and return one of the patient's reminders. Someone else's reminder, and a
    deleted one, look like a missing one (404)."""
    entry = db.scalar(
        select(PersonalReminder)
        .where(
            PersonalReminder.id == reminder_id,
            PersonalReminder.patient_id == patient.id,
            PersonalReminder.is_deleted.is_(False),
        )
        .with_for_update()
    )
    if entry is None:
        raise ApiError(404, "reminder_not_found", "This reminder was not found.")
    return entry


def edit_reminder(
    db: Session, patient: User, reminder_id: uuid.UUID, data: ReminderUpdate
) -> ReminderOut:
    entry = _own_reminder(db, patient, reminder_id)
    changes = data.model_dump(
        include=data.model_fields_set,
        exclude={"schedule", "shared_with_doctors", "catalog_product_id"},
    )
    changed = any(getattr(entry, field) != value for field, value in changes.items())
    for field, value in changes.items():
        setattr(entry, field, value)

    if data.schedule is not None and data.schedule.stored() != entry.schedule:
        ensure_end_not_past(db, patient.id, data.schedule)
        entry.version = replace_version(
            db, SOURCE, entry.id, data.schedule, patient_timezone(db, patient.id), clock.now()
        )
        entry.schedule = data.schedule.stored()
        changed = True
    if changed:
        audit_change(db, patient, "personal_reminder.updated", entry)

    if "catalog_product_id" in data.model_fields_set:
        product_id = data.catalog_product_id
        if product_id != entry.catalog_product_id:
            if product_id is not None:
                catalog_products.active_product(db, product_id)
            entry.catalog_product_id = product_id
            action = (
                "personal_reminder.product_linked"
                if product_id
                else "personal_reminder.product_unlinked"
            )
            audit_change(db, patient, action, entry)

    sharing = data.shared_with_doctors
    if sharing is not None and sharing != entry.shared_with_doctors:
        entry.shared_with_doctors = sharing
        action = "personal_reminder.shared" if sharing else "personal_reminder.unshared"
        audit_change(db, patient, action, entry)

    db.commit()
    db.refresh(entry)
    return to_out(db, [entry])[0]


def delete_reminder(db: Session, patient: User, reminder_id: uuid.UUID) -> None:
    """Soft delete: hidden everywhere and no more occurrences; answers already given are
    kept (SRS 6.5 rule 5). Doctors no longer see it, even if it was shared."""
    entry = _own_reminder(db, patient, reminder_id)
    now = clock.now()
    entry.is_deleted = True
    entry.deleted_at = now
    close_version(db, SOURCE, entry.id, now)
    audit_change(db, patient, "personal_reminder.deleted", entry)
    db.commit()
