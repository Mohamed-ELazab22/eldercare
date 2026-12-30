import uuid
from datetime import date, datetime

from pydantic import BaseModel

# --- home dashboards (FR-067, FR-068; ADR-031) -------------------------------------------


class LowAdherencePatient(BaseModel):
    patient_id: uuid.UUID
    full_name: str
    taken: int
    skipped: int
    not_recorded: int  # shown, never counted against the patient (BR-010)
    taken_percent: int  # of answered doses


class UnansweredPatient(BaseModel):
    patient_id: uuid.UUID
    full_name: str
    unanswered: int  # doses of today whose time has passed, with no answer yet
    earliest_at: datetime


class DoctorDashboard(BaseModel):
    low_adherence: list[LowAdherencePatient]
    unanswered_today: list[UnansweredPatient]
    patients: int  # active relationships
    patients_not_sharing_medications: int


class HighPainAnswer(BaseModel):
    referral_id: uuid.UUID
    patient_name: str
    exercise_name: str
    pain_level: int
    scheduled_at: datetime
    responded_at: datetime


class QuietPlan(BaseModel):
    referral_id: uuid.UUID
    patient_name: str
    plan_title: str
    last_answer_at: datetime | None


class PhysiotherapistDashboard(BaseModel):
    high_pain: list[HighPainAnswer]
    no_answers: list[QuietPlan]
    accepted_referrals: int


# --- Patient progress (FR-026; ADR-031 amendment) -----------------------------------------


class WeekAdherence(BaseModel):
    week_start: date  # first local day of the week
    week_end: date  # last local day (today for the last week)
    taken: int
    skipped: int
    not_recorded: int
    taken_percent: int | None  # of answered doses; None when nothing was answered


class PainPoint(BaseModel):
    scheduled_at: datetime
    pain_level: int
    exercise_name: str
    referral_id: uuid.UUID


class ProgressEvent(BaseModel):
    at: datetime
    kind: str
    label: str | None  # medication name, physiotherapist name or report type
    actor_name: str | None
    referral_id: uuid.UUID | None = None


class WeekMind(BaseModel):
    """Daily mind exercises in one week (M13, ADR-039): engagement data, not a test."""

    week_start: date
    week_end: date
    days_played: int  # local days with at least one game (0-7)
    correct_percent: int | None  # counted games only; None under 3 days played


class SharedParts(BaseModel):
    medications: bool
    rehabilitation: bool
    medical_records: bool = False


class PatientProgress(BaseModel):
    patient_id: uuid.UUID
    timezone: str
    shared: SharedParts
    adherence: list[WeekAdherence] | None  # None: not shared with the caller
    pain: list[PainPoint] | None
    # Doctor only, with `medical_records` (ADR-039). None for the patient themself: the
    # share-correct line can go down, and the patient is never shown that.
    mind: list[WeekMind] | None = None
    events: list[ProgressEvent]  # newest first
