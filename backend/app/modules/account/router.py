"""/account endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.access import CurrentUser
from app.core.database import get_db
from app.modules.account import service
from app.modules.account.schemas import DeactivateRequest

router = APIRouter(prefix="/account", tags=["account"])


@router.post("/deactivate", status_code=204)
def deactivate(
    body: DeactivateRequest, user: CurrentUser, db: Annotated[Session, Depends(get_db)]
) -> Response:
    """Deactivate your own account (needs your password). Sessions end immediately and
    you can no longer log in. Your records are kept. This cannot be undone."""
    service.deactivate_account(db, user, body.password)
    return Response(status_code=204)
