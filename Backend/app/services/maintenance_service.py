"""Automatic closure of stale rating windows.

After OTP verification both parties have ``RATING_WINDOW_HOURS`` to rate. If a
window expires (including the case where nobody rated at all), the complaint is
closed so the customer's per-customer active-complaint lock is released.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.core.state_machine import can_transition
from app.models import (
    Booking,
    BookingStatus,
    Complaint,
    ComplaintStatus,
    ComplaintStatusHistory,
    NotificationType,
    ServiceRequest,
)
from app.services import notification_service


def _record(db: Session, complaint: Complaint, note: str) -> None:
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.complaint_id,
            status=complaint.status.value,
            note=note,
        )
    )


def close_stale_ratings(db: Session, *, window_hours: int | None = None) -> list[int]:
    """Close bookings whose rating window has expired. Idempotent.

    Returns the booking ids that were closed in this pass.
    """
    hours = settings.rating_window_hours if window_hours is None else window_hours
    if hours <= 0:
        return []

    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    window_start = func.coalesce(
        Booking.completed_at, Booking.accepted_at, Booking.requested_at
    )
    bookings = db.execute(
        select(Booking)
        .where(
            Booking.booking_status.in_(
                (BookingStatus.COMPLETION_VERIFIED, BookingStatus.RATING_PENDING)
            ),
            window_start < cutoff,
        )
        .options(
            joinedload(Booking.service_request)
            .joinedload(ServiceRequest.complaint)
            .joinedload(Complaint.customer),
            joinedload(Booking.provider),
        )
    ).scalars().all()

    closed: list[int] = []
    for booking in bookings:
        complaint = booking.service_request.complaint
        if complaint.status == ComplaintStatus.COMPLETION_VERIFIED:
            if not can_transition(complaint.status, ComplaintStatus.RATING_PENDING):
                continue
            complaint.status = ComplaintStatus.RATING_PENDING
            _record(db, complaint, "Rating window opened")
        if complaint.status != ComplaintStatus.RATING_PENDING:
            continue
        if not can_transition(complaint.status, ComplaintStatus.COMPLETED):
            continue

        complaint.status = ComplaintStatus.COMPLETED
        booking.booking_status = BookingStatus.COMPLETED
        _record(db, complaint, "Rating window expired; complaint closed automatically")
        closed.append(booking.booking_id)

        notification_service.create(
            db,
            complaint.customer.user_id,
            title="Complaint closed",
            message="The rating window expired. Your complaint was closed automatically.",
            type=NotificationType.RATING,
            booking_id=booking.booking_id,
        )
        notification_service.create(
            db,
            booking.provider.user_id,
            title="Job closed",
            message="The rating window expired. This job was closed automatically.",
            type=NotificationType.RATING,
            booking_id=booking.booking_id,
        )

    if closed:
        db.commit()
    return closed
