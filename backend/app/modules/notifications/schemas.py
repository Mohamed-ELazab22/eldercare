import uuid
from datetime import datetime

from pydantic import BaseModel


class NotificationOut(BaseModel):
    id: uuid.UUID
    type: str
    actor_name: str | None  # the app builds the sentence from type and actor_name
    reference_type: str
    reference_id: uuid.UUID
    is_read: bool
    read_at: datetime | None
    created_at: datetime


class NotificationList(BaseModel):
    items: list[NotificationOut]
    unread_count: int


class UnreadCount(BaseModel):
    unread_count: int
