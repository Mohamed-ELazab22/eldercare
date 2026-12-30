"""FastAPI application entry point.

Run locally (from backend/):  uvicorn app.main:app --reload
API docs:                     http://127.0.0.1:8000/docs
"""

from fastapi import APIRouter, FastAPI

from app import __version__
from app.adapters.asr import warm_up as warm_up_speech_model
from app.core.body_limit import BodySizeLimit
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.rate_limit import register_rate_limiting
from app.modules.account.router import router as account_router
from app.modules.auth.router import router as auth_router
from app.modules.care.router import invitations_router, relationships_router
from app.modules.dashboard.router import dashboard_router, progress_router
from app.modules.food.router import food_router
from app.modules.health.router import router as health_router
from app.modules.instructions.models import MAX_AUDIO_BYTES
from app.modules.instructions.router import (
    instructions_router,
    patient_instructions_router,
    referral_instructions_router,
)
from app.modules.medications.router import adherence_router, me_router, reminders_router
from app.modules.medications.router import router as medications_router
from app.modules.mind.router import mind_router
from app.modules.notifications.router import router as notifications_router
from app.modules.patients.router import router as patients_router
from app.modules.profiles.router import router as profiles_router
from app.modules.records.models import MAX_DOCUMENT_BYTES
from app.modules.records.router import documents_router
from app.modules.records.router import router as records_router
from app.modules.rehab.router import (
    exercise_adherence_router,
    me_exercises_router,
    patient_referrals_router,
    referrals_router,
)
from app.modules.safety.router import catalog_router, checks_router

API_PREFIX = "/api/v1"
# The largest document plus room for the multipart form around it.
MAX_BODY_BYTES = MAX_DOCUMENT_BYTES + 64 * 1024
# A voice instruction upload (FR-058): the largest recording plus the form around it.
LARGE_UPLOADS = (
    (
        API_PREFIX + r"/patients/[^/]+/instructions/voice",
        MAX_AUDIO_BYTES + 64 * 1024,
        "The recording is too large. The limit is 25 MB.",
    ),
)


def create_app() -> FastAPI:
    app = FastAPI(title=get_settings().app_name, version=__version__)
    warm_up_speech_model()
    register_error_handlers(app)
    register_rate_limiting(app)
    app.add_middleware(BodySizeLimit, max_bytes=MAX_BODY_BYTES, large_paths=LARGE_UPLOADS)

    api = APIRouter(prefix=API_PREFIX)
    api.include_router(health_router)
    api.include_router(auth_router)
    api.include_router(profiles_router)
    api.include_router(account_router)
    api.include_router(invitations_router)
    api.include_router(relationships_router)
    api.include_router(patients_router)
    api.include_router(records_router)
    api.include_router(documents_router)
    api.include_router(medications_router)
    api.include_router(reminders_router)
    api.include_router(me_router)
    api.include_router(adherence_router)
    api.include_router(catalog_router)
    api.include_router(checks_router)
    api.include_router(patient_referrals_router)
    api.include_router(referrals_router)
    api.include_router(patient_instructions_router)
    api.include_router(notifications_router)
    api.include_router(dashboard_router)
    api.include_router(progress_router)
    api.include_router(referral_instructions_router)
    api.include_router(instructions_router)
    api.include_router(exercise_adherence_router)
    api.include_router(me_exercises_router)
    api.include_router(food_router)
    api.include_router(mind_router)
    app.include_router(api)
    return app


app = create_app()
