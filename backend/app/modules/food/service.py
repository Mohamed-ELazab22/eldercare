"""Food check-in logic (M11, ADR-037).

Who sees what:
- The patient saves one answer a day (chips, never a level) and, for a Major DDInter row
  with one of their medicines only, gets the one calm line. The line uses every active
  medicine of theirs that the catalog knows, including their own unshared personal
  reminders linked to a product (their own data, shown to nobody else).
- The doctor (`medications` scope) reads a plain diary of every food logged, and
  separately the known DDInter rows between those foods and the medicines the patient
  shares. Nothing is ever called safe: a food or medicine without DDInter food data is
  simply not checked, and the screen says so once.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.food import chips as food_chips
from app.modules.food.models import AlcoholAnswer, FoodCheckin, FoodCheckinItem, FoodSettings
from app.modules.food.schemas import (
    CheckinOut,
    CheckinSave,
    ChipList,
    ChipOut,
    DiaryDay,
    DiaryItem,
    FoodLog,
    KnownInteraction,
    MedicineRef,
    SavedOut,
    SettingsOut,
    SettingsSave,
    TodayOut,
)
from app.modules.medications.common import patient_today
from app.modules.medications.models import (
    DoctorMedication,
    DoctorMedicationIngredient,
    MedicationStatus,
    PersonalReminder,
)
from app.modules.safety.importing import name_key
from app.modules.safety.models import (
    CatalogProductIngredient,
    Ingredient,
    InteractionKind,
    InteractionPair,
    InteractionSubject,
    Severity,
    SubjectType,
)
from app.modules.scheduling.versions import patient_timezone

LOG_DAYS_DEFAULT = 7
LOG_DAYS_MAX = 30
_RANK = {"major": 0, "moderate": 1, "minor": 2, "unknown": 3}


def chip_list() -> ChipList:
    return ChipList(
        chips=[
            ChipOut(
                key=c.key,
                kind=c.kind,
                label_en=c.label_en,
                label_ar=c.label_ar,
                examples_en=c.examples_en,
                examples_ar=c.examples_ar,
            )
            for c in food_chips.daily_chips()
        ]
    )


# --- medicines --------------------------------------------------------------------------


@dataclass
class _Medicine:
    ref: MedicineRef
    ingredients: list[Ingredient] = field(default_factory=list)


def _local_date(moment: datetime, zone: ZoneInfo) -> date:
    return moment.astimezone(zone).date()


def _medicines(
    db: Session, patient_id: uuid.UUID, start: date, end: date, zone: ZoneInfo, shared_only: bool
) -> list[tuple[_Medicine, date, date]]:
    """Medicines active on some day of [start, end], each with the first and last day of
    that range it was active. Doctor-managed medications by their dates and stop time;
    personal reminders from creation to deletion (shared ones only for the doctor)."""
    found: list[tuple[_Medicine, date, date]] = []
    for row in db.scalars(
        select(DoctorMedication)
        .where(DoctorMedication.patient_id == patient_id)
        .order_by(DoctorMedication.created_at, DoctorMedication.id)
    ):
        first = max(row.start_date, start)
        last = end
        if row.end_date is not None:
            last = min(last, row.end_date)
        if row.status == MedicationStatus.STOPPED and row.stopped_at is not None:
            last = min(last, _local_date(row.stopped_at, zone))
        if first <= last:
            ref = MedicineRef(kind="doctor_medication", id=row.id, name=row.entered_name)
            found.append((_Medicine(ref), first, last))
    reminders = select(PersonalReminder).where(PersonalReminder.patient_id == patient_id)
    if shared_only:
        reminders = reminders.where(PersonalReminder.shared_with_doctors.is_(True))
    for row in db.scalars(reminders.order_by(PersonalReminder.created_at, PersonalReminder.id)):
        first = max(_local_date(row.created_at, zone), start)
        last = end
        if row.is_deleted and row.deleted_at is not None:
            last = min(last, _local_date(row.deleted_at, zone))
        if first <= last:
            ref = MedicineRef(
                kind="personal_reminder",
                id=row.id,
                name=row.medication_name,
                verification="patient_reported_unverified",
            )
            found.append((_Medicine(ref), first, last))
    _add_ingredients(db, [m for m, _, _ in found])
    return found


def _add_ingredients(db: Session, medicines: list[_Medicine]) -> None:
    """Catalog product ingredients, or a doctor's confirmed ingredients (ADR-036)."""
    medication_ids = [m.ref.id for m in medicines if m.ref.kind == "doctor_medication"]
    reminder_ids = [m.ref.id for m in medicines if m.ref.kind == "personal_reminder"]
    product_of: dict[uuid.UUID, uuid.UUID] = {}
    if medication_ids:
        for row_id, product_id in db.execute(
            select(DoctorMedication.id, DoctorMedication.catalog_product_id).where(
                DoctorMedication.id.in_(medication_ids)
            )
        ):
            if product_id is not None:
                product_of[row_id] = product_id
    if reminder_ids:
        for row_id, product_id in db.execute(
            select(PersonalReminder.id, PersonalReminder.catalog_product_id).where(
                PersonalReminder.id.in_(reminder_ids)
            )
        ):
            if product_id is not None:
                product_of[row_id] = product_id
    by_product: dict[uuid.UUID, list[Ingredient]] = defaultdict(list)
    if product_of:
        for product_id, ingredient in db.execute(
            select(CatalogProductIngredient.product_id, Ingredient)
            .join(Ingredient, Ingredient.id == CatalogProductIngredient.ingredient_id)
            .where(CatalogProductIngredient.product_id.in_(set(product_of.values())))
            .order_by(Ingredient.name)
        ):
            by_product[product_id].append(ingredient)
    confirmed: dict[uuid.UUID, list[Ingredient]] = defaultdict(list)
    if medication_ids:
        for medication_id, ingredient in db.execute(
            select(DoctorMedicationIngredient.medication_id, Ingredient)
            .join(Ingredient, Ingredient.id == DoctorMedicationIngredient.ingredient_id)
            .where(DoctorMedicationIngredient.medication_id.in_(medication_ids))
            .order_by(Ingredient.name)
        ):
            confirmed[medication_id].append(ingredient)
    for medicine in medicines:
        if medicine.ref.id in product_of:
            medicine.ingredients = list(by_product[product_of[medicine.ref.id]])
        else:
            medicine.ingredients = list(confirmed.get(medicine.ref.id, []))


# --- DDInter food rows ----------------------------------------------------------------


def _food_subjects(db: Session, keys: set[str]) -> dict[str, list[InteractionSubject]]:
    """The stored DDInter food items of each chip that is checked (or the alcohol
    question). A food item missing from the database simply has no rows."""
    chips = food_chips.by_key()
    wanted = {name_key(item): key for key in keys if key in chips for item in chips[key].food_items}
    found: dict[str, list[InteractionSubject]] = defaultdict(list)
    if not wanted:
        return found
    for subject in db.scalars(
        select(InteractionSubject).where(
            InteractionSubject.subject_type == SubjectType.FOOD,
            InteractionSubject.name_key.in_(list(wanted)),
        )
    ):
        found[wanted[subject.name_key]].append(subject)
    return found


def _food_rows(
    db: Session, subject_ids: set[uuid.UUID], ingredient_ids: set[uuid.UUID]
) -> list[InteractionPair]:
    if not subject_ids or not ingredient_ids:
        return []
    return list(
        db.scalars(
            select(InteractionPair).where(
                InteractionPair.kind == InteractionKind.DRUG_FOOD,
                InteractionPair.subject_b_id.in_(subject_ids),
                InteractionPair.ingredient_a_id.in_(ingredient_ids),
                # "No interaction" from a source is never a finding and never shown.
                InteractionPair.severity != Severity.NO_INTERACTION,
            )
        )
    )


def _major_keys(db: Session, patient_id: uuid.UUID, keys: set[str]) -> list[str]:
    """Which of these chips (or the alcohol question) have a Major DDInter row with one
    of the patient's medicines active today, shared or not."""
    zone = ZoneInfo(patient_timezone(db, patient_id))
    today = patient_today(db, patient_id)
    medicines = _medicines(db, patient_id, today, today, zone, shared_only=False)
    ingredient_ids = {i.id for m, _, _ in medicines for i in m.ingredients}
    subjects = _food_subjects(db, keys)
    key_of = {s.id: key for key, rows in subjects.items() for s in rows}
    rows = _food_rows(db, set(key_of), ingredient_ids)
    return sorted({key_of[r.subject_b_id] for r in rows if r.severity == Severity.MAJOR})


# --- the patient ----------------------------------------------------------------------


def _checkin_out(db: Session, checkin: FoodCheckin) -> CheckinOut:
    keys = db.scalars(
        select(FoodCheckinItem.chip_key).where(FoodCheckinItem.checkin_id == checkin.id)
    )
    order = {c.key: n for n, c in enumerate(food_chips.all_chips())}
    return CheckinOut(
        date=checkin.local_date,
        chip_keys=sorted(keys, key=lambda k: order.get(k, len(order))),
        none_of_these=checkin.none_of_these,
        other_text=checkin.other_text,
        answered_at=checkin.answered_at,
    )


def _today_checkin(db: Session, patient_id: uuid.UUID, today: date) -> FoodCheckin | None:
    return db.scalar(
        select(FoodCheckin).where(
            FoodCheckin.patient_id == patient_id, FoodCheckin.local_date == today
        )
    )


def today(db: Session, patient: User) -> TodayOut:
    day = patient_today(db, patient.id)
    checkin = _today_checkin(db, patient.id, day)
    return TodayOut(
        date=day,
        checkin=_checkin_out(db, checkin) if checkin else None,
        alcohol_asked=db.get(FoodSettings, patient.id) is not None,
    )


def save_today(db: Session, patient: User, body: CheckinSave) -> SavedOut:
    """Save (or replace) today's answer. Only today, in the patient's time zone: a past
    day that was not answered stays Not Recorded."""
    daily = {c.key for c in food_chips.daily_chips()}
    unknown = sorted(set(body.chip_keys) - daily)
    if unknown:
        raise ApiError(422, "unknown_food_chip", "Unknown food chip.", {"chips": unknown})
    day = patient_today(db, patient.id)
    settings = db.get(FoodSettings, patient.id)
    checkin = _today_checkin(db, patient.id, day)
    if checkin is None:
        checkin = FoodCheckin(patient_id=patient.id, local_date=day)
        db.add(checkin)
    else:
        checkin.version += 1
        for item in db.scalars(
            select(FoodCheckinItem).where(FoodCheckinItem.checkin_id == checkin.id)
        ):
            db.delete(item)
    checkin.none_of_these = body.none_of_these
    checkin.other_text = body.other_text
    checkin.alcohol = settings.alcohol if settings else None
    db.flush()
    for key in body.chip_keys:
        db.add(FoodCheckinItem(checkin_id=checkin.id, chip_key=key))
    # The chips are health information: the audit row holds the version only.
    audit.record(
        db,
        actor_id=patient.id,
        action="food_checkin.saved",
        resource_type="food_checkin",
        resource_id=checkin.id,
        details={"version": str(checkin.version)},
    )
    db.commit()
    checked = {k for k in body.chip_keys if food_chips.by_key()[k].kind == "checked"}
    return SavedOut(
        checkin=_checkin_out(db, checkin),
        notice_chip_keys=_major_keys(db, patient.id, checked),
    )


def settings(db: Session, patient: User) -> SettingsOut:
    row = db.get(FoodSettings, patient.id)
    return SettingsOut(
        alcohol=row.alcohol if row else None, answered_at=row.answered_at if row else None
    )


def save_settings(db: Session, patient: User, body: SettingsSave) -> SettingsOut:
    """The one-time alcohol answer: yes, no, or prefer not to say (skipped); changeable.
    Days already saved keep the answer they had; today's answer is updated too."""
    row = db.get(FoodSettings, patient.id)
    if row is None:
        row = FoodSettings(patient_id=patient.id, alcohol=body.alcohol)
        db.add(row)
    else:
        row.alcohol = body.alcohol
        row.answered_at = clock.now()
    checkin = _today_checkin(db, patient.id, patient_today(db, patient.id))
    if checkin is not None:
        checkin.alcohol = body.alcohol
    # The answer itself is not audited, only that the settings changed.
    audit.record(
        db, actor_id=patient.id, action="food_settings.saved", resource_type="food_settings"
    )
    db.commit()
    notice = body.alcohol == AlcoholAnswer.YES and bool(
        _major_keys(db, patient.id, {food_chips.ALCOHOL})
    )
    db.refresh(row)
    return SettingsOut(alcohol=row.alcohol, answered_at=row.answered_at, notice=notice)


# --- the doctor -----------------------------------------------------------------------


def food_log(db: Session, doctor: User, patient_id: uuid.UUID, days: int) -> FoodLog:
    """The diary (every food logged, plain) and the known DDInter rows between those
    foods and the shared medicines active on the days they were logged. Access (doctor,
    relationship, `medications` scope) is checked by the router before this runs."""
    timezone = patient_timezone(db, patient_id)
    zone = ZoneInfo(timezone)
    end = patient_today(db, patient_id)
    start = end - timedelta(days=days - 1)
    checkins = {
        c.local_date: c
        for c in db.scalars(
            select(FoodCheckin).where(
                FoodCheckin.patient_id == patient_id,
                FoodCheckin.local_date >= start,
                FoodCheckin.local_date <= end,
            )
        )
    }
    items: dict[uuid.UUID, list[str]] = defaultdict(list)
    if checkins:
        for checkin_id, key in db.execute(
            select(FoodCheckinItem.checkin_id, FoodCheckinItem.chip_key).where(
                FoodCheckinItem.checkin_id.in_([c.id for c in checkins.values()])
            )
        ):
            items[checkin_id].append(key)
    chips = food_chips.by_key()
    order = {c.key: n for n, c in enumerate(food_chips.all_chips())}

    diary: list[DiaryDay] = []
    eaten: dict[str, set[date]] = defaultdict(set)  # chip key -> days it was logged
    day = end
    while day >= start:
        checkin = checkins.get(day)
        if checkin is None:
            diary.append(DiaryDay(date=day, status="not_recorded"))
        else:
            keys = sorted(items[checkin.id], key=lambda k: order.get(k, len(order)))
            diary.append(
                DiaryDay(
                    date=day,
                    status="answered",
                    none_of_these=checkin.none_of_these,
                    items=[
                        DiaryItem(
                            key=k,
                            label_en=chips[k].label_en if k in chips else k,
                            label_ar=chips[k].label_ar if k in chips else k,
                            other_text=checkin.other_text if k == food_chips.OTHER else None,
                        )
                        for k in keys
                    ],
                )
            )
            for k in keys:
                if k in chips and chips[k].kind == "checked":
                    eaten[k].add(day)
            if checkin.alcohol == AlcoholAnswer.YES:
                eaten[food_chips.ALCOHOL].add(day)
        day -= timedelta(days=1)

    medicines = _medicines(db, patient_id, start, end, zone, shared_only=True)
    subjects = _food_subjects(db, set(eaten))
    subject_key = {s.id: key for key, rows in subjects.items() for s in rows}
    subject_name = {s.id: s.name for rows in subjects.values() for s in rows}
    ingredient_ids = {i.id for m, _, _ in medicines for i in m.ingredients}
    rows = _food_rows(db, set(subject_key), ingredient_ids)
    by_ingredient: dict[uuid.UUID, list[InteractionPair]] = defaultdict(list)
    for row in rows:
        by_ingredient[row.ingredient_a_id].append(row)

    found: list[KnownInteraction] = []
    for medicine, first, last in medicines:
        for ingredient in medicine.ingredients:
            for row in by_ingredient.get(ingredient.id, []):
                key = subject_key[row.subject_b_id]
                dates = sorted(d for d in eaten[key] if first <= d <= last)
                if not dates:
                    continue
                chip = chips[key]
                found.append(
                    KnownInteraction(
                        food_key=key,
                        food_label_en=chip.label_en,
                        food_label_ar=chip.label_ar,
                        from_settings=chip.kind == "settings",
                        ddinter_food_item=subject_name[row.subject_b_id],
                        medicine=medicine.ref,
                        ingredient=ingredient.name,
                        severity=row.severity,
                        source_severity_raw=row.source_severity_raw,
                        mechanism=(row.details or {}).get("mechanism"),
                        management=(row.details or {}).get("management"),
                        source_version=row.source_version,
                        dates=dates,
                    )
                )
    found.sort(key=lambda f: (_RANK.get(f.severity, 9), f.food_label_en, f.medicine.name))
    unchecked = [
        m.ref
        for m, _, _ in medicines
        if not m.ingredients or any(i.ddinter_pages_version is None for i in m.ingredients)
    ]
    settings_row = db.get(FoodSettings, patient_id)
    audit.record(
        db,
        actor_id=doctor.id,
        action="record.viewed",
        resource_type="patient",
        resource_id=patient_id,
        details={"section": "food_log"},
    )
    db.commit()
    return FoodLog(
        patient_id=patient_id,
        timezone=timezone,
        start=start,
        end=end,
        alcohol=settings_row.alcohol if settings_row else None,
        alcohol_answered_at=settings_row.answered_at if settings_row else None,
        diary=diary,
        interactions=found,
        medicines_without_food_data=unchecked,
    )


def check_days(days: int) -> int:
    if not 1 <= days <= LOG_DAYS_MAX:
        raise ApiError(422, "invalid_days", f"days must be between 1 and {LOG_DAYS_MAX}.")
    return days
