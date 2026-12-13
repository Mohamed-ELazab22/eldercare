"""Fixed specialty codes per provider role (M1 decision 6). The app shows localized labels
(ar/en); the API stores and returns only these codes. "other" has no free-text part."""

from app.core.roles import Role

DOCTOR_SPECIALTIES = (
    "general_practice",
    "internal_medicine",
    "geriatrics",
    "cardiology",
    "neurology",
    "orthopedics",
    "endocrinology",
    "rheumatology",
    "pulmonology",
    "nephrology",
    "other",
)

PHYSIOTHERAPIST_SPECIALTIES = (
    "orthopedic",
    "neurological",
    "geriatric",
    "cardiopulmonary",
    "sports",
    "other",
)

SPECIALTIES_BY_ROLE: dict[str, tuple[str, ...]] = {
    Role.DOCTOR: DOCTOR_SPECIALTIES,
    Role.PHYSIOTHERAPIST: PHYSIOTHERAPIST_SPECIALTIES,
}

# Every valid code, for the database CHECK constraint (which cannot see the user's role;
# the service checks the role-specific list).
ALL_SPECIALTIES = tuple(dict.fromkeys(DOCTOR_SPECIALTIES + PHYSIOTHERAPIST_SPECIALTIES))
