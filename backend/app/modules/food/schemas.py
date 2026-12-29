"""Food check-in API shapes (M11, ADR-037).

Patient-facing shapes never carry a medicine, a level or the word "interaction":
`notice` only says whether to show the one calm line (a Major only)."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.auth.schemas import StrictModel
from app.modules.food.models import OTHER_TEXT_MAX

AlcoholValue = Literal["yes", "no", "prefer_not"]


class ChipOut(BaseModel):
    key: str
    kind: Literal["checked", "diary", "other"]
    label_en: str
    label_ar: str
    examples_en: str
    examples_ar: str


class ChipList(BaseModel):
    chips: list[ChipOut]


class CheckinSave(StrictModel):
    chip_keys: list[str] = Field(default_factory=list, max_length=20)
    none_of_these: bool = False
    other_text: str | None = Field(default=None, max_length=OTHER_TEXT_MAX)

    @model_validator(mode="after")
    def _one_answer(self) -> "CheckinSave":
        if self.other_text is not None:
            self.other_text = self.other_text.strip() or None
        if self.none_of_these == bool(self.chip_keys):
            raise ValueError("Choose foods, or 'None of these', not both and not neither.")
        if len(set(self.chip_keys)) != len(self.chip_keys):
            raise ValueError("A chip is listed twice.")
        if self.other_text is not None and "other" not in self.chip_keys:
            raise ValueError("Text is allowed only with 'Something else'.")
        return self


class CheckinOut(BaseModel):
    date: date
    chip_keys: list[str]
    none_of_these: bool
    other_text: str | None
    answered_at: datetime


class TodayOut(BaseModel):
    date: date
    checkin: CheckinOut | None
    alcohol_asked: bool  # the one-time question was answered or skipped


class SavedOut(BaseModel):
    checkin: CheckinOut
    # Chips that get the calm line: a Major DDInter row with one of the patient's
    # medicines. Nothing else about it is sent to the patient's app.
    notice_chip_keys: list[str]


class SettingsSave(StrictModel):
    alcohol: AlcoholValue


class SettingsOut(BaseModel):
    alcohol: AlcoholValue | None
    answered_at: datetime | None
    notice: bool = False  # show the calm line (a Major with one of the medicines)


# --- the doctor's view ---------------------------------------------------------------


class DiaryItem(BaseModel):
    key: str
    label_en: str
    label_ar: str
    other_text: str | None = None


class DiaryDay(BaseModel):
    date: date
    status: Literal["answered", "not_recorded"]
    none_of_these: bool = False
    items: list[DiaryItem] = []


class MedicineRef(BaseModel):
    kind: Literal["doctor_medication", "personal_reminder"]
    id: uuid.UUID
    name: str
    verification: Literal["patient_reported_unverified"] | None = None


class KnownInteraction(BaseModel):
    """One DDInter row between a logged food and a medicine active on those days."""

    food_key: str
    food_label_en: str
    food_label_ar: str
    from_settings: bool  # the alcohol answer, not a daily chip
    ddinter_food_item: str
    medicine: MedicineRef
    ingredient: str
    severity: Literal["major", "moderate", "minor", "unknown"]
    source_severity_raw: str
    mechanism: str | None
    management: str | None
    source: Literal["DDInter"] = "DDInter"
    source_version: str
    dates: list[date]


class FoodLog(BaseModel):
    patient_id: uuid.UUID
    timezone: str
    start: date
    end: date
    alcohol: AlcoholValue | None
    alcohol_answered_at: datetime | None
    diary: list[DiaryDay]
    interactions: list[KnownInteraction]
    # Shared medicines active in the period that have no DDInter food data at all (no
    # drug page, not linked to the catalog): their foods were not checked. Listed once,
    # never per food, and never read as "no interaction".
    medicines_without_food_data: list[MedicineRef]
