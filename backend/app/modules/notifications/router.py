"""Notification endpoints (FR-069, FR-070). Every role has them; each caller sees and
marks only their own notifications (core/access.py require_notification)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.access import CurrentUser, require_notification
from app.core.database import get_db
from app.modules.notifications import service
from app.modules.notifications.schemas import NotificationList, NotificationOut, UnreadCount

Db = Annotated[Session, Depends(get_db)]

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationList)
def list_notifications(user: CurrentUser, db: Db, unread_only: bool = False) -> NotificationList:
    """The newest 50, newest first, with the unread count. The app polls this."""
    return service.list_mine(db, user.id, unread_only)


@router.get("/unread-count", response_model=UnreadCount)
def unread_count(user: CurrentUser, db: Db) -> UnreadCount:
    return service.unread_count(db, user.id)


@router.post("/read-all", response_model=UnreadCount)
def read_all(user: CurrentUser, db: Db) -> UnreadCount:
    return service.read_all(db, user.id)


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(
    notification_id: uuid.UUID, user: CurrentUser, db: Db, request: Request
) -> NotificationOut:
    row = require_notification(db, user, notification_id, request)
    return service.set_read(db, row, True)


@router.post("/{notification_id}/unread", response_model=NotificationOut)
def mark_unread(
    notification_id: uuid.UUID, user: CurrentUser, db: Db, request: Request
) -> NotificationOut:
    row = require_notification(db, user, notification_id, request)
    return service.set_read(db, row, False)
