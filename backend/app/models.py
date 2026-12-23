"""Imports every model module so their tables are registered on Base.metadata.

Alembic (migrations/env.py) and the tests import this module; add new model modules here.
"""

from app.core.audit import AuditLog
from app.modules.auth.models import RefreshToken, User
from app.modules.care.models import CareRelationship, ConnectionInvitation, ConsentRecord
from app.modules.medications.models import (
    DoctorMedication,
    MedicationAdherenceLog,
    PersonalReminder,
)
from app.modules.profiles.models import PatientProfile, ProviderProfile
from app.modules.records.models import (
    Allergy,
    Diagnosis,
    MedicalDocument,
    MedicalHistoryEntry,
    VitalSign,
)
from app.modules.safety.models import (
    CatalogProduct,
    CatalogProductIngredient,
    DataSource,
    Ingredient,
    InteractionPair,
    SafetyCheck,
    SafetyCheckFinding,
)
from app.modules.scheduling.models import ScheduleVersion

__all__ = [
    "Allergy",
    "AuditLog",
    "CareRelationship",
    "CatalogProduct",
    "CatalogProductIngredient",
    "ConnectionInvitation",
    "ConsentRecord",
    "DataSource",
    "Diagnosis",
    "DoctorMedication",
    "Ingredient",
    "InteractionPair",
    "MedicalDocument",
    "MedicalHistoryEntry",
    "MedicationAdherenceLog",
    "PatientProfile",
    "PersonalReminder",
    "ProviderProfile",
    "RefreshToken",
    "SafetyCheck",
    "SafetyCheckFinding",
    "ScheduleVersion",
    "User",
    "VitalSign",
]
