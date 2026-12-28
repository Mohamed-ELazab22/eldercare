"""Request and response bodies for medications, personal reminders, occurrences and
adherence (FR-027–FR-037).

Every response item carries `record_type`, so the app can never show a personal reminder
as a prescription (FR-031, BR-006). Responses use UTC times.
"""

import uuid
from datetime import date
from typing import ClassVar, Literal

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.modules.auth.schemas import StrictModel
from app.modules.records.schemas import RecordUpdate, UtcDatetime, _text
from app.modules.safety.schemas import CatalogItem
from app.modules.scheduling.schemas import Schedule

MedicationName = _text(200)
Dosage = _text(200)
Instructions = _text(1000)
StopReason = _text(200)

# --- doctor-managed medications (FR-027, FR-028) ------------------------------------


class MedicationCreate(StrictModel):
    """A confirmed catalog product (its ingredients come from the catalog, FR-027), a
    free-text name saved as `unmapped`, or a free-text name with the ingredients the
    doctor confirmed from the ingredient list, saved as `confirmed` (FR-038a, ADR-036).
    Either way a safety check comes first (FR-039): safety_check_id is a check by this
    doctor for this patient and this product (or this free-text name and the same
    confirmed ingredients), decided "proceeded", less than 30 minutes old (M5 point I)."""

    catalog_product_id: uuid.UUID | None = None
    entered_name: MedicationName | None = Field(
        default=None,
        description="Required for free text; with a product, defaults to its name.",
    )
    ingredient_ids: list[uuid.UUID] | None = Field(
        default=None,
        min_length=1,
        max_length=10,
        description="Only with free text: the confirmed ingredients the check ran with.",
    )
    dosage: Dosage = Field(examples=["1 tablet 5 mg"])
    instructions: Instructions | None = Field(default=None, examples=["After breakfast"])
    schedule: Schedule
    safety_check_id: uuid.UUID

    @model_validator(mode="after")
    def _name_or_product(self) -> "MedicationCreate":
        if self.catalog_product_id is None and self.entered_name is None:
            raise ValueError("Give catalog_product_id or entered_name.")
        if self.ingredient_ids is not None and self.catalog_product_id is not None:
            raise ValueError("Confirmed ingredients are only for a medicine not in the catalog.")
        return self


class MedicationLink(StrictModel):
    """Link an unmapped medication to a catalog product, once (M5 decision 9), with a
    safety check run for that medication (CheckCreate.medication_id)."""

    catalog_product_id: uuid.UUID
    safety_check_id: uuid.UUID


class MedicationUpdate(RecordUpdate):
    """The name cannot change: a different medicine is a new prescription (and, from M5,
    gets its own safety check). A schedule change starts a new schedule version."""

    NOT_NULLABLE: ClassVar[tuple[str, ...]] = ("dosage", "schedule")

    dosage: Dosage | None = None
    instructions: Instructions | None = None
    schedule: Schedule | None = None


class MedicationStop(StrictModel):
    reason: StopReason | None = None


class PersonOut(BaseModel):
    user_id: uuid.UUID
    full_name: str


class ConfirmedIngredients(BaseModel):
    ingredients: list[str]
    confirmed_by: PersonOut
    confirmed_at: UtcDatetime
    origin: Literal["ai_suggestion", "doctor_selected"]


class MedicationOut(BaseModel):
    record_type: Literal["doctor_medication"] = "doctor_medication"
    id: uuid.UUID
    patient_id: uuid.UUID
    prescriber: PersonOut
    entered_name: str
    mapping_status: Literal["mapped", "unmapped", "confirmed"]
    catalog_product: CatalogItem | None = Field(
        description="The confirmed product; null for free text (unmapped or confirmed)."
    )
    confirmed_ingredients: ConfirmedIngredients | None = Field(
        default=None,
        description="For `confirmed` only (ADR-036): the active ingredients a doctor "
        "confirmed, who confirmed them and when. Not from the catalog.",
    )
    safety_check_id: uuid.UUID | None = Field(
        description="The check it was saved or linked with; null for M4 medications."
    )
    dosage: str
    instructions: str | None
    schedule: Schedule
    status: Literal["active", "stopped"]
    # status, plus "completed" once the end date has passed (derived, never stored)
    state: Literal["active", "stopped", "completed"]
    stopped_at: UtcDatetime | None
    stopped_reason: str | None
    version: int
    created_at: UtcDatetime
    updated_at: UtcDatetime


class MedicationList(BaseModel):
    items: list[MedicationOut]


def medication_state(status: str, end_date: date | None, today: date) -> str:
    if status == "active" and end_date is not None and end_date < today:
        return "completed"
    return status


# --- personal reminders (FR-029, FR-030) ---------------------------------------------

DosageNote = _text(200)


class ReminderCreate(StrictModel):
    medication_name: MedicationName
    catalog_product_id: uuid.UUID | None = Field(
        default=None,
        description="Optional link to a catalog product, so a shared reminder is included "
        "in doctors' safety checks (M5 decision 10).",
    )
    dosage_note: DosageNote | None = None
    schedule: Schedule
    shared_with_doctors: bool = Field(
        default=False,
        description="Linked doctors with the medications scope will see it, labelled "
        '"patient-reported, unverified".',
    )


class ReminderUpdate(RecordUpdate):
    """A schedule change starts a new schedule version."""

    NOT_NULLABLE: ClassVar[tuple[str, ...]] = (
        "medication_name",
        "schedule",
        "shared_with_doctors",
    )

    medication_name: MedicationName | None = None
    catalog_product_id: uuid.UUID | None = Field(default=None, description="null removes the link")
    dosage_note: DosageNote | None = None
    schedule: Schedule | None = None
    shared_with_doctors: bool | None = None


class ReminderOut(BaseModel):
    record_type: Literal["personal_reminder"] = "personal_reminder"
    # Always the same label: the patient entered it and no doctor has checked it (FR-030).
    verification: Literal["patient_reported_unverified"] = "patient_reported_unverified"
    id: uuid.UUID
    patient_id: uuid.UUID
    medication_name: str
    catalog_product: CatalogItem | None = None
    dosage_note: str | None
    schedule: Schedule
    shared_with_doctors: bool
    version: int
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ReminderList(BaseModel):
    items: list[ReminderOut]


# --- occurrences (FR-032, FR-035; SRS 6.5 rule 3) ------------------------------------

OccurrenceStatus = Literal["taken", "skipped", "due", "not_recorded"]


class AnswerWindow(BaseModel):
    """When an answer is accepted: from 1 hour before until 24 hours after (rule 4)."""

    opens_at: UtcDatetime
    closes_at: UtcDatetime


class OccurrenceOut(BaseModel):
    source_type: Literal["doctor_medication", "personal_reminder"]
    source_id: uuid.UUID
    # Shown in the app after tapping a notification; never put in notification text.
    medication_name: str
    # The linked catalog product's Arabic brand name, shown when the app is in Arabic;
    # null for free text and generic entries (they keep medication_name).
    medication_name_ar: str | None = None
    dosage: str | None
    scheduled_at: UtcDatetime
    schedule_version: int
    # taken/skipped if answered; otherwise due until 24 hours after, then not_recorded.
    # not_recorded is derived and never means missed or not taken (BR-010).
    status: OccurrenceStatus
    answer_window: AnswerWindow
    responded_at: UtcDatetime | None = None
    # active, stopped (doctor medication) or deleted (personal reminder). An occurrence
    # from before a stop can still be answered; a deleted reminder's cannot.
    source_state: Literal["active", "stopped", "deleted"]
    # Personal reminders are patient-reported and unverified (FR-030).
    verification: Literal["prescribed", "patient_reported_unverified"]


class OccurrenceList(BaseModel):
    items: list[OccurrenceOut]
    timezone: str = Field(description="The patient's profile time zone (it wins over the phone's).")
    server_time: UtcDatetime


# --- adherence (FR-034, FR-036, FR-037; BR-017) ---------------------------------------


class AnswerCreate(StrictModel):
    source_type: Literal["doctor_medication", "personal_reminder"]
    source_id: uuid.UUID
    scheduled_at: AwareDatetime = Field(description="The occurrence time from /me/occurrences.")
    response: Literal["taken", "skipped"]
    client_operation_id: uuid.UUID = Field(
        description="Made by the app once per answer and reused when the same request is "
        "retried, so a retry never creates a second answer."
    )


class AnswerOut(BaseModel):
    id: uuid.UUID
    source_type: Literal["doctor_medication", "personal_reminder"]
    source_id: uuid.UUID
    scheduled_at: UtcDatetime
    response: Literal["taken", "skipped"]
    responded_at: UtcDatetime
    client_operation_id: uuid.UUID
    schedule_version: int


class AdherenceCounts(BaseModel):
    taken: int = 0
    skipped: int = 0
    not_recorded: int = 0
    # Not part of the summary yet: these can still be answered.
    due: int = 0


class SourceSummary(AdherenceCounts):
    source_type: Literal["doctor_medication", "personal_reminder"]
    source_id: uuid.UUID
    medication_name: str
    source_state: Literal["active", "stopped", "deleted"]
    verification: Literal["prescribed", "patient_reported_unverified"]


class AdherenceSummary(BaseModel):
    days: Literal[7, 30]
    period_start: UtcDatetime = Field(description="Local midnight, days - 1 days ago.")
    period_end: UtcDatetime = Field(description="Now; occurrences still to come are left out.")
    timezone: str
    totals: AdherenceCounts
    by_source: list[SourceSummary]
    items: list[OccurrenceOut] = Field(description="Every occurrence in the period, newest first.")
