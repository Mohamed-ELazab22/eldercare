"""The four consent scopes (SRS FR-014). There are no others."""

from enum import StrEnum


class Scope(StrEnum):
    MEDICAL_RECORDS = "medical_records"  # history, diagnoses, allergies, vital signs
    MEDICATIONS = "medications"  # doctor-managed medications, adherence, shared reminders
    DOCUMENTS = "documents"  # medical documents
    REHABILITATION = "rehabilitation"  # referrals, plans, progress reports


ALL_SCOPES: tuple[str, ...] = tuple(scope.value for scope in Scope)
