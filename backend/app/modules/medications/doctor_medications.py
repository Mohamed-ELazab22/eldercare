"""Doctor-managed medications (FR-027, FR-028; BR-005, BR-016).

The router has already run the access policy (doctor role, active relationship, the
`medications` scope) before anything here is called. What is left:
- only the prescribing doctor edits or stops a medication (BR-016);
- a stopped medication cannot be edited or stopped again (409); the doctor prescribes it
  again instead;
- every change also updates the schedule versions in the same transaction.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.access import deny
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.medications.common import (
    audit_change,
    audit_read,
    patient_today,
    provider_names,
)
from app.modules.medications.models import DoctorMedication, MedicationStatus
from app.modules.medications.schemas import (
    MedicationCreate,
    MedicationList,
    MedicationOut,
    MedicationStop,
    MedicationUpdate,
    PersonOut,
    medication_state,
)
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
    names = provider_names(db, {row.doctor_id for row in rows})
    today = patient_today(db, rows[0].patient_id)  # all rows belong to one patient
    return [
        MedicationOut(
            id=row.id,
            patient_id=row.patient_id,
            prescriber=PersonOut(user_id=row.doctor_id, full_name=names[row.doctor_id]),
            entered_name=row.entered_name,
            mapping_status=row.mapping_status,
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


def _ensure_end_not_past(db: Session, patient_id: uuid.UUID, schedule: Schedule) -> None:
    """A new or changed schedule must not have ended already (that would be a record of
    the past, not a prescription)."""
    if schedule.end_date is not None and schedule.end_date < patient_today(db, patient_id):
        raise ApiError(422, "end_date_in_past", "The end date cannot be in the past.")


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
    _ensure_end_not_past(db, patient_id, data.schedule)
    now = clock.now()
    entry = DoctorMedication(
        patient_id=patient_id,
        doctor_id=user.id,
        entered_name=data.entered_name,
        dosage=data.dosage,
        instructions=data.instructions,
        schedule=data.schedule.stored(),
        start_date=data.schedule.start_date,
        end_date=data.schedule.end_date,
    )
    db.add(entry)
    db.flush()  # creates the id
    start_first_version(db, SOURCE, entry.id, data.schedule, patient_timezone(db, patient_id), now)
    audit_change(db, user, "medication.created", entry)
    db.commit()
    return to_out(db, [entry])[0]


def _own_active_medication(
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
    entry = _own_active_medication(db, user, patient_id, medication_id)
    changes = data.model_dump(include=data.model_fields_set, exclude={"schedule"})
    for field, value in changes.items():
        setattr(entry, field, value)

    if data.schedule is not None and data.schedule.stored() != entry.schedule:
        _ensure_end_not_past(db, patient_id, data.schedule)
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


def stop_medication(
    db: Session,
    user: User,
    patient_id: uuid.UUID,
    medication_id: uuid.UUID,
    data: MedicationStop,
) -> MedicationOut:
    """No occurrences after this moment; answers already given are kept (SRS 6.5)."""
    entry = _own_active_medication(db, user, patient_id, medication_id)
    now = clock.now()
    entry.status = MedicationStatus.STOPPED
    entry.stopped_at = now
    entry.stopped_reason = data.reason
    close_version(db, SOURCE, entry.id, now)
    audit_change(db, user, "medication.stopped", entry)
    db.commit()
    db.refresh(entry)
    return to_out(db, [entry])[0]
