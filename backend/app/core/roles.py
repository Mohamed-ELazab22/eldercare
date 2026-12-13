"""The three user roles (SRS FR-001, FR-008). There is no Admin role."""

from enum import StrEnum


class Role(StrEnum):
    PATIENT = "patient"
    DOCTOR = "doctor"
    PHYSIOTHERAPIST = "physiotherapist"


# Doctors and physiotherapists share one profile table and are demo accounts (FR-007).
PROVIDER_ROLES = frozenset({Role.DOCTOR, Role.PHYSIOTHERAPIST})
