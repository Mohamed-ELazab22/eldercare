"""Health check: tells the app whether the backend and its database are reachable."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import __version__
from app.core.database import get_db
from app.core.errors import ApiError

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    database: str
    version: str


@router.get("/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db)) -> HealthResponse:  # noqa: B008 (FastAPI pattern)
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise ApiError(
            503,
            "service_unavailable",
            "The database is not reachable.",
            {"database": "unavailable"},
        ) from exc
    return HealthResponse(status="ok", database="ok", version=__version__)
