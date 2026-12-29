"""Request and response bodies for referrals and rehabilitation (FR-047–FR-056a;
ADR-030).

The Limited Referral Preview (FR-049) is its own response model, ReferralPreview, with
exactly reason, goals and precautions plus id, status and dates: a physiotherapist
before acceptance can never receive a patient name or a document, because the model
has no field for it. ReferralClosed is even smaller (for a physiotherapist after an
accepted referral was cancelled). Responses use UTC times.
"""

import uuid
from typing import ClassVar, Literal

from pydantic import AwareDatetime, BaseModel, Field

from app.modules.auth.schemas import StrictModel
from app.modules.profiles.schemas import PatchModel
from app.modules.records.schemas import UtcDatetime, _text
from app.modules.scheduling.schemas import Schedule

Reason = _text(1000)
LongText = _text(1000)
ShortReason = _text(500)
Title = _text(200)
ReportText = _text(4000)
CommentText = _text(2000)

MAX_SHARED_DOCUMENTS = 10

# --- referrals ---------------------------------------------------------------------------


class ReferralCreate(StrictModel):
    physiotherapist_id: uuid.UUID
    reason: Reason
    goals: LongText | None = None
    precautions: LongText | None = None
    document_ids: list[uuid.UUID] = Field(
        default_factory=list,
        max_length=MAX_SHARED_DOCUMENTS,
        description="Documents of this patient to propose for sharing; needs the documents "
        "scope. The patient confirms or unticks them when consenting.",
    )


class ReferralConsent(StrictModel):
    document_ids: list[uuid.UUID] = Field(
        default_factory=list,
        description="The proposed documents the patient keeps; any not listed are not "
        "shared. Only proposed documents may be listed.",
    )


class ReferralReject(StrictModel):
    reason: ShortReason


class PersonOut(BaseModel):
    user_id: uuid.UUID
    full_name: str


class PatientOut(PersonOut):
    age: int | None = None


class SharedDocumentOut(BaseModel):
    document_id: uuid.UUID
    title: str
    mime_type: str
    status: Literal["proposed", "active", "revoked"]


class ReferralOut(BaseModel):
    """The full referral: for the patient, a doctor with the rehabilitation scope, and the
    physiotherapist after acceptance (and, without documents, after completion)."""

    view: Literal["full", "plan_and_reports"]
    id: uuid.UUID
    status: str
    reason: str
    goals: str | None
    precautions: str | None
    rejection_reason: str | None
    cancel_reason: str | None
    patient: PatientOut | None = Field(
        description="Null for the physiotherapist after completion (no patient details)."
    )
    doctor: PersonOut
    physiotherapist: PersonOut
    documents: list[SharedDocumentOut] | None = Field(
        description="Null when the caller may not see documents: a doctor without the "
        "documents scope, or the physiotherapist outside acceptance."
    )
    has_plan: bool
    created_at: UtcDatetime
    patient_consented_at: UtcDatetime | None
    accepted_at: UtcDatetime | None
    closed_at: UtcDatetime | None


class ReferralPreview(BaseModel):
    """Limited Referral Preview (FR-049): nothing that identifies the patient."""

    view: Literal["preview"] = "preview"
    id: uuid.UUID
    status: str
    reason: str
    goals: str | None
    precautions: str | None
    rejection_reason: str | None
    created_at: UtcDatetime


class ReferralClosed(BaseModel):
    """For the physiotherapist after an accepted referral was cancelled: only that it
    ended; the reports they wrote stay readable."""

    view: Literal["reports_only"] = "reports_only"
    id: uuid.UUID
    status: str
    closed_at: UtcDatetime | None


AnyReferral = ReferralOut | ReferralPreview | ReferralClosed


class ReferralList(BaseModel):
    items: list[AnyReferral]


# --- plans and exercises -------------------------------------------------------------------


class ExerciseFields(StrictModel):
    name: Title
    sets: int = Field(ge=1, le=20)
    repetitions: int = Field(ge=1, le=100)
    hold_seconds: int | None = Field(default=None, ge=1, le=600)
    notes: LongText | None = None
    schedule: Schedule


class ExerciseCreate(ExerciseFields):
    pass


class ExerciseUpdate(PatchModel):
    NOT_NULLABLE: ClassVar[tuple[str, ...]] = ("name", "sets", "repetitions", "schedule")

    name: Title | None = None
    sets: int | None = Field(default=None, ge=1, le=20)
    repetitions: int | None = Field(default=None, ge=1, le=100)
    hold_seconds: int | None = Field(default=None, ge=1, le=600)
    notes: LongText | None = None
    schedule: Schedule | None = None


class PlanCreate(StrictModel):
    title: Title
    goals: LongText | None = None
    exercises: list[ExerciseCreate] = Field(default_factory=list, max_length=20)


class PlanUpdate(PatchModel):
    NOT_NULLABLE: ClassVar[tuple[str, ...]] = ("title",)

    title: Title | None = None
    goals: LongText | None = None


class ExerciseOut(BaseModel):
    id: uuid.UUID
    name: str
    sets: int
    repetitions: int
    hold_seconds: int | None
    notes: str | None
    schedule: Schedule
    is_active: bool
    version: int
    ended_at: UtcDatetime | None


class PlanOut(BaseModel):
    id: uuid.UUID
    referral_id: uuid.UUID
    title: str
    goals: str | None
    status: Literal["active", "completed", "cancelled"]
    exercises: list[ExerciseOut]
    created_at: UtcDatetime
    closed_at: UtcDatetime | None


# --- occurrences and answers ---------------------------------------------------------------


class ExerciseAnswerCreate(StrictModel):
    exercise_id: uuid.UUID
    scheduled_at: AwareDatetime
    response: Literal["completed", "skipped"] = Field(
        description='"completed" is shown as Done, "skipped" as Not done.'
    )
    pain_level: int | None = Field(default=None, ge=0, le=10, description="Only with Done.")
    difficulty: Literal["easy", "ok", "hard"] | None = Field(
        default=None, description="Only with Done."
    )
    client_operation_id: uuid.UUID


class ExerciseAnswerOut(BaseModel):
    id: uuid.UUID
    exercise_id: uuid.UUID
    scheduled_at: UtcDatetime
    response: Literal["completed", "skipped"]
    pain_level: int | None
    difficulty: Literal["easy", "ok", "hard"] | None
    responded_at: UtcDatetime
    client_operation_id: uuid.UUID
    schedule_version: int


class ExerciseOccurrenceOut(BaseModel):
    exercise_id: uuid.UUID
    scheduled_at: UtcDatetime
    schedule_version: int
    # The exercise as it was for this occurrence's version.
    name: str
    sets: int
    repetitions: int
    hold_seconds: int | None
    notes: str | None
    status: Literal["completed", "skipped", "due", "not_recorded"]
    opens_at: UtcDatetime
    closes_at: UtcDatetime
    pain_level: int | None = None
    difficulty: Literal["easy", "ok", "hard"] | None = None
    high_pain: bool = Field(default=False, description="Pain 7 or above (FR-068).")


class OccurrenceCounts(BaseModel):
    completed: int = 0
    skipped: int = 0
    due: int = 0
    not_recorded: int = 0


class OccurrenceList(BaseModel):
    period_start: UtcDatetime
    period_end: UtcDatetime
    timezone: str
    counts: OccurrenceCounts
    items: list[ExerciseOccurrenceOut]


class MyExerciseOccurrence(BaseModel):
    """One upcoming or recent exercise occurrence of the patient (M12, ADR-038), for the
    phone's reminders and the assistant. The name is for the app only: the phone never
    puts it in notification text."""

    exercise_id: uuid.UUID
    referral_id: uuid.UUID
    scheduled_at: UtcDatetime
    name: str
    status: Literal["completed", "skipped", "due", "not_recorded"]
    opens_at: UtcDatetime
    closes_at: UtcDatetime


class MyExerciseOccurrences(BaseModel):
    items: list[MyExerciseOccurrence]
    timezone: str
    server_time: UtcDatetime


# --- reports ---------------------------------------------------------------------------------


class ReportCreateText(StrictModel):
    summary: ReportText
    observations: ReportText | None = None


class ReportCreate(ReportCreateText):
    report_type: Literal["progress_note", "final_report"] = "progress_note"


class ReportVersionOut(BaseModel):
    version: int
    summary: str
    observations: str | None
    created_at: UtcDatetime


class CommentCreate(StrictModel):
    body: CommentText


class CommentOut(BaseModel):
    id: uuid.UUID
    doctor: PersonOut
    body: str
    created_at: UtcDatetime


class ReportOut(BaseModel):
    id: uuid.UUID
    report_type: Literal["progress_note", "final_report"]
    physiotherapist: PersonOut
    latest: ReportVersionOut
    version_count: int
    comments: list[CommentOut]
    created_at: UtcDatetime


class ReportList(BaseModel):
    items: list[ReportOut]


class ReportHistory(BaseModel):
    report_id: uuid.UUID
    versions: list[ReportVersionOut]


class PlanComplete(StrictModel):
    final_report: ReportCreateText | None = Field(
        default=None, description="Optional final report, written while completing."
    )
