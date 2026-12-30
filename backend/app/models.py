"""Imports every model module so their tables are registered on Base.metadata.

Alembic (migrations/env.py) and the tests import this module; add new model modules here.
"""

from app.core.audit import AuditLog
from app.modules.auth.models import RefreshToken, User
from app.modules.care.models import CareRelationship, ConnectionInvitation, ConsentRecord
from app.modules.food.models import FoodCheckin, FoodCheckinItem, FoodSettings
from app.modules.instructions.models import (
    AiDraftRun,
    Instruction,
    InstructionVersion,
    Transcript,
    VoiceRecording,
)
from app.modules.medications.models import (
    DoctorMedication,
    MedicationAdherenceLog,
    PersonalReminder,
)
from app.modules.mind.models import MindExerciseResult
from app.modules.notifications.models import Notification
from app.modules.profiles.models import PatientProfile, ProviderProfile
from app.modules.records.models import (
    Allergy,
    Diagnosis,
    MedicalDocument,
    MedicalHistoryEntry,
    VitalSign,
)
from app.modules.rehab.models import (
    Exercise,
    ExerciseAdherenceLog,
    ExerciseVersion,
    ProgressReport,
    ProgressReportVersion,
    Referral,
    ReferralDocumentShare,
    RehabPlan,
    ReportComment,
)
from app.modules.safety.models import (
    CatalogProduct,
    CatalogProductIngredient,
    DataSource,
    Ingredient,
    InteractionPair,
    InteractionSubject,
    SafetyCheck,
    SafetyCheckFinding,
)
from app.modules.scheduling.models import ScheduleVersion

__all__ = [
    "FoodCheckin",
    "FoodCheckinItem",
    "FoodSettings",
    "AiDraftRun",
    "Instruction",
    "InstructionVersion",
    "Transcript",
    "VoiceRecording",
    "ReportComment",
    "RehabPlan",
    "ReferralDocumentShare",
    "Referral",
    "ProgressReportVersion",
    "ProgressReport",
    "ExerciseVersion",
    "ExerciseAdherenceLog",
    "Exercise",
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
    "InteractionSubject",
    "MedicalDocument",
    "MedicalHistoryEntry",
    "MedicationAdherenceLog",
    "MindExerciseResult",
    "Notification",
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
