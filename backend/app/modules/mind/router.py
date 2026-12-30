"""Daily mind exercise endpoints (M13, ADR-039).

/me/mind-exercises is the patient's own data only. The doctor's weekly trend is a part
of the Patient progress screen (`medical_records` scope), not a route of its own.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.access import require_roles
from app.core.database import get_db
from app.core.roles import Role
from app.modules.auth.models import User
from app.modules.mind import service
from app.modules.mind.schemas import ResultSave, TodayOut

Db = Annotated[Session, Depends(get_db)]
Patient = Annotated[User, Depends(require_roles(Role.PATIENT))]

mind_router = APIRouter(tags=["mind exercises"])


@mind_router.get("/me/mind-exercises")
def get_today(user: Patient, db: Db) -> TodayOut:
    """Which games are already done today (in your time zone)."""
    return service.today(db, user)


@mind_router.post("/me/mind-exercises", status_code=201)
def save_result(user: Patient, body: ResultSave, db: Db, response: Response) -> TodayOut:
    """Save today's result for one game: 201 the first time, 200 (nothing changed) if
    that game was already done today."""
    saved, created = service.save(db, user, body)
    if not created:
        response.status_code = 200
    return saved
