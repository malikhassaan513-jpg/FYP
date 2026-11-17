"""Notification schemas (spec §4.7)."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    notification_id: int
    user_id: int
    booking_id: int | None = None
    type: str
    title: str
    message: str
    is_read: bool
    created_at: datetime

    @field_validator("type", mode="before")
    @classmethod
    def _enum_to_value(cls, value):
        return getattr(value, "value", value)


class MarkAllReadResponse(BaseModel):
    marked: int
