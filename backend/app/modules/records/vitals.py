"""Vital signs (FR-022, FR-023; limits in SRS 6.7).

The limits catch typing mistakes. They are NOT clinical limits: a value inside a range is
not thereby normal or safe, and nothing here interprets a value.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.records.common import (
    apply_changes,
    audit_change,
    audit_read,
    own_entry,
    save_new,
    to_out,
)
from app.modules.records.models import VitalSign
from app.modules.records.schemas import (
    BloodPressure,
    SingleValue,
    VitalCreate,
    VitalList,
    VitalOut,
    VitalType,
    VitalUpdate,
)

# The phone's clock may be slightly ahead of the server's.
FUTURE_TOLERANCE = timedelta(minutes=5)

SYSTOLIC = (60, 260)  # mmHg
DIASTOLIC = (30, 160)  # mmHg
# Inclusive limits and whether one decimal place is allowed.
SINGLE_VALUE_LIMITS: dict[str, tuple[int, int, bool]] = {
    "heart_rate": (20, 250, False),  # beats per minute
    "temperature": (30, 43, True),  # degrees Celsius
    "oxygen_saturation": (50, 100, False),  # percent
    "weight": (20, 300, True),  # kilograms
}


def _out_of_range(field: str, low: int, high: int) -> ApiError:
    # Names the field and its limits, never the submitted value.
    return ApiError(
        422,
        "vital_out_of_range",
        "The value is outside the accepted range. Check what was typed.",
        {"field": field, "min": low, "max": high},
    )


def _invalid(message: str) -> ApiError:
    return ApiError(422, "vital_value_invalid", message)


def checked_value(vital_type: VitalType, value: BloodPressure | SingleValue) -> dict:
    """Check a value against SRS 6.7 and return the JSON to store."""
    if vital_type == "blood_pressure":
        if not isinstance(value, BloodPressure):
            raise _invalid("Blood pressure needs a systolic and a diastolic value.")
        for field, (low, high) in (("systolic", SYSTOLIC), ("diastolic", DIASTOLIC)):
            if not low <= getattr(value, field) <= high:
                raise _out_of_range(field, low, high)
        if value.systolic <= value.diastolic:
            raise _invalid("The systolic value must be higher than the diastolic value.")
        return {"systolic": value.systolic, "diastolic": value.diastolic}

    if not isinstance(value, SingleValue):
        raise _invalid("This vital sign needs a single value.")
    low, high, decimals_allowed = SINGLE_VALUE_LIMITS[vital_type]
    number: Decimal = value.value
    if not low <= number <= high:
        raise _out_of_range("value", low, high)
    if number == number.to_integral_value():
        return {"value": int(number)}
    if not decimals_allowed:
        raise _invalid("This vital sign must be a whole number.")
    return {"value": float(number)}


def checked_time(measured_at: datetime) -> datetime:
    """Past times are fine; at most 5 minutes in the future (SRS 6.7)."""
    if measured_at > datetime.now(UTC) + FUTURE_TOLERANCE:
        raise ApiError(422, "measured_in_future", "The measurement time cannot be in the future.")
    return measured_at


def list_vitals(
    db: Session,
    user: User,
    patient_id: uuid.UUID,
    vital_type: VitalType | None,
    days: int | None,
    limit: int,
    offset: int,
) -> VitalList:
    conditions = [VitalSign.patient_id == patient_id]
    if vital_type is not None:
        conditions.append(VitalSign.vital_type == vital_type)
    if days is not None:
        conditions.append(VitalSign.measured_at >= datetime.now(UTC) - timedelta(days=days))

    total = db.scalar(select(func.count()).select_from(VitalSign).where(*conditions))
    rows = db.scalars(
        select(VitalSign)
        .where(*conditions)
        .order_by(VitalSign.measured_at.desc(), VitalSign.id)
        .limit(limit)
        .offset(offset)
    ).all()
    result = VitalList(items=to_out(db, VitalOut, rows), total=total)
    audit_read(db, user, patient_id, VitalSign)
    return result


def add_vital(db: Session, user: User, patient_id: uuid.UUID, data: VitalCreate) -> VitalOut:
    entry = VitalSign(
        patient_id=patient_id,
        recorded_by_id=user.id,
        recorder_role=user.role,
        vital_type=data.vital_type,
        value=checked_value(data.vital_type, data.value),
        measured_at=checked_time(data.measured_at),
    )
    return save_new(db, user, entry, VitalOut)


def edit_vital(
    db: Session, user: User, patient_id: uuid.UUID, entry_id: uuid.UUID, data: VitalUpdate
) -> VitalOut:
    """The value and the time can be corrected; the type cannot change."""
    entry = own_entry(db, user, VitalSign, patient_id, entry_id)
    changes: dict = {}
    if data.value is not None:
        changes["value"] = checked_value(entry.vital_type, data.value)
    if data.measured_at is not None:
        changes["measured_at"] = checked_time(data.measured_at)
    apply_changes(db, user, entry, changes)
    return to_out(db, VitalOut, [entry])[0]


def delete_vital(db: Session, user: User, patient_id: uuid.UUID, entry_id: uuid.UUID) -> None:
    """Permanent (BR-014). The router lets only the patient in; own_entry() then refuses
    anything a doctor recorded."""
    entry = own_entry(db, user, VitalSign, patient_id, entry_id)
    audit_change(db, user, "record.deleted", entry)
    db.delete(entry)
    db.commit()
