"""In-app notifications (DB rows + polling — FYP scope)."""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Notification, NotificationType, User


def create(
    db: Session,
    user_id: int | None,
    *,
    title: str,
    message: str,
    type: NotificationType = NotificationType.SYSTEM,
    booking_id: int | None = None,
) -> Notification | None:
    """Add a notification; silently skips users that have no login account."""
    if user_id is None:
        return None
    note = Notification(
        user_id=user_id,
        booking_id=booking_id,
        type=type,
        title=title,
        message=message,
    )
    db.add(note)
    return note


def list_for_user(db: Session, user: User) -> list[Notification]:
    stmt = (
        select(Notification)
        .where(Notification.user_id == user.user_id)
        # unread first, then newest
        .order_by(Notification.is_read.asc(), Notification.created_at.desc())
    )
    return list(db.execute(stmt).scalars().all())


def mark_read(db: Session, user: User, notification_id: int) -> Notification:
    note = db.get(Notification, notification_id)
    # 404 (not 403) so one user cannot probe another user's notification ids.
    if note is None or note.user_id != user.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    note.is_read = True
    db.commit()
    db.refresh(note)
    return note


def mark_all_read(db: Session, user: User) -> int:
    notes = db.execute(
        select(Notification).where(Notification.user_id == user.user_id, Notification.is_read.is_(False))
    ).scalars().all()
    for note in notes:
        note.is_read = True
    db.commit()
    return len(notes)
