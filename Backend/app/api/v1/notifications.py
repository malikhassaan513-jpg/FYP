"""Notification endpoints (spec §4.7) — DB rows + polling."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models import User
from app.schemas.notification import MarkAllReadResponse, NotificationResponse
from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=list[NotificationResponse])
def list_notifications(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[NotificationResponse]:
    return [NotificationResponse.model_validate(n) for n in notification_service.list_for_user(db, user)]


@router.post("/read-all", response_model=MarkAllReadResponse)
def read_all(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MarkAllReadResponse:
    return MarkAllReadResponse(marked=notification_service.mark_all_read(db, user))


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def read_one(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationResponse:
    return NotificationResponse.model_validate(notification_service.mark_read(db, user, notification_id))
