"""Food check-in endpoints (M11, ADR-037).

- /food/chips: the daily chips, for any signed-in user.
- /me/food-checkin and /me/food-settings: the patient's own answers only.
- /patients/{id}/food-log: doctors with an active relationship and the `medications`
  scope (FR-014). Patients and physiotherapists are refused, so no level ever reaches the
  patient's app.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.access import CurrentUser, patient_access, require_roles
from app.core.database import get_db
from app.core.roles import Role
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.food import service
from app.modules.food.schemas import (
    CheckinSave,
    ChipList,
    FoodLog,
    SavedOut,
    SettingsOut,
    SettingsSave,
    TodayOut,
)

Db = Annotated[Session, Depends(get_db)]
Doctor = Annotated[User, Depends(require_roles(Role.DOCTOR))]
Patient = Annotated[User, Depends(require_roles(Role.PATIENT))]
ReadMedications = Annotated[uuid.UUID, Depends(patient_access(Scope.MEDICATIONS, "read"))]

food_router = APIRouter(tags=["food"])


@food_router.get("/food/chips")
def list_chips(user: CurrentUser) -> ChipList:
    """The daily food chips in both languages (the alcohol question is not one of them)."""
    return service.chip_list()


@food_router.get("/me/food-checkin")
def get_today(user: Patient, db: Db) -> TodayOut:
    """Today's answer (in your time zone), or none yet."""
    return service.today(db, user)


@food_router.put("/me/food-checkin")
def save_today(user: Patient, body: CheckinSave, db: Db) -> SavedOut:
    """Save or replace today's answer. `notice_chip_keys` says which chips get the one
    calm line; nothing else about medicines is returned."""
    return service.save_today(db, user, body)


@food_router.get("/me/food-settings")
def get_settings(user: Patient, db: Db) -> SettingsOut:
    """Your one-time, optional alcohol answer (none if never asked)."""
    return service.settings(db, user)


@food_router.put("/me/food-settings")
def save_settings(user: Patient, body: SettingsSave, db: Db) -> SettingsOut:
    """Answer, skip (`prefer_not`) or change the alcohol question."""
    return service.save_settings(db, user, body)


@food_router.get("/patients/{patient_id}/food-log")
def food_log(
    user: Doctor,
    patient_id: ReadMedications,
    db: Db,
    days: Annotated[int, Query(description="How many days back, today included")] = (
        service.LOG_DAYS_DEFAULT
    ),
) -> FoodLog:
    """The food diary and the known DDInter rows with the shared medicines."""
    return service.food_log(db, user, patient_id, service.check_days(days))
