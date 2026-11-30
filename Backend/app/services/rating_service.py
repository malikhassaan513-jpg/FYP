"""Two-way ratings after OTP-verified completion (spec §4.6)."""
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.state_machine import can_transition
from app.models import (
    Booking,
    BookingStatus,
    Complaint,
    ComplaintStatus,
    ComplaintStatusHistory,
    NotificationType,
    Provider,
    Rating,
    RatingFrom,
    ServiceRequest,
)
from app.schemas.rating import RatingCreate
from app.services import notification_service, provider_service


def _load_booking(db: Session, booking_id: int) -> Booking:
    booking = db.execute(
        select(Booking)
        .where(Booking.booking_id == booking_id)
        .options(
            joinedload(Booking.service_request)
            .joinedload(ServiceRequest.complaint)
            .joinedload(Complaint.customer),
            joinedload(Booking.provider),
        )
    ).scalars().first()
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    return booking


def _record(db: Session, complaint: Complaint, note: str) -> None:
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.complaint_id,
            status=complaint.status.value,
            note=note,
        )
    )


def _advance(complaint: Complaint, target: ComplaintStatus) -> bool:
    if not can_transition(complaint.status, target):
        return False
    complaint.status = target
    return True


def _recompute_provider_rating(db: Session, provider: Provider) -> None:
    average = db.execute(
        select(func.avg(Rating.rating))
        .join(Booking, Rating.booking_id == Booking.booking_id)
        .where(
            Booking.provider_id == provider.provider_id,
            Rating.from_role == RatingFrom.CUSTOMER,
        )
    ).scalar()
    if average is not None:
        provider.rating_average = round(float(average), 2)


def create_rating(db: Session, user, payload: RatingCreate) -> Rating:
    booking = _load_booking(db, payload.booking_id)
    complaint = booking.service_request.complaint

    if booking.booking_status not in (BookingStatus.COMPLETION_VERIFIED, BookingStatus.RATING_PENDING):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ratings are allowed only after completion is OTP-verified",
        )

    if user.role.value == "customer":
        from_role = RatingFrom.CUSTOMER
        to_user_id = booking.provider.user_id
        if user.customer is None or booking.customer_id != user.customer.customer_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    else:
        provider = provider_service.get_provider_for_user(db, user)
        from_role = RatingFrom.PROVIDER
        to_user_id = booking.customer.user_id
        if booking.provider_id != provider.provider_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

    already = db.execute(
        select(Rating).where(Rating.booking_id == booking.booking_id, Rating.from_role == from_role)
    ).scalars().first()
    if already is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already rated this booking",
        )

    rating = Rating(
        booking_id=booking.booking_id,
        from_user_id=user.user_id,
        from_role=from_role,
        to_user_id=to_user_id,
        rating=payload.rating,
        comment=payload.comment,
    )
    db.add(rating)
    db.flush()

    rows = db.execute(select(Rating).where(Rating.booking_id == booking.booking_id)).scalars().all()
    rated_roles = {row.from_role for row in rows}
    customer_rated = RatingFrom.CUSTOMER in rated_roles
    provider_rated = RatingFrom.PROVIDER in rated_roles
    # Seeded providers without a linked login cannot rate — don't lock the customer.
    complete = customer_rated and (provider_rated or booking.provider.user_id is None)

    if complaint.status == ComplaintStatus.COMPLETION_VERIFIED:
        if _advance(complaint, ComplaintStatus.RATING_PENDING):
            _record(db, complaint, "Rating window opened")

    if complete:
        if complaint.status == ComplaintStatus.RATING_PENDING and _advance(
            complaint, ComplaintStatus.COMPLETED
        ):
            _record(db, complaint, "Both parties rated; complaint closed")
        booking.booking_status = BookingStatus.COMPLETED
        booking.completed_at = booking.completed_at or datetime.now(timezone.utc)
        notification_service.create(
            db,
            booking.customer.user_id,
            title="Complaint completed",
            message="Both parties submitted ratings. Your complaint is now complete.",
            type=NotificationType.RATING,
            booking_id=booking.booking_id,
        )
        notification_service.create(
            db,
            booking.provider.user_id,
            title="Job closed",
            message="Both parties submitted ratings. This job is now complete.",
            type=NotificationType.RATING,
            booking_id=booking.booking_id,
        )
    elif from_role == RatingFrom.CUSTOMER:
        notification_service.create(
            db,
            booking.provider.user_id,
            title="New rating received",
            message=f"The customer rated you {payload.rating}/5.",
            type=NotificationType.RATING,
            booking_id=booking.booking_id,
        )
    else:
        notification_service.create(
            db,
            booking.customer.user_id,
            title="New rating received",
            message=f"The provider rated you {payload.rating}/5.",
            type=NotificationType.RATING,
            booking_id=booking.booking_id,
        )

    if customer_rated:
        _recompute_provider_rating(db, booking.provider)

    db.commit()
    db.refresh(rating)
    return rating


def provider_rating_summary(db: Session, provider_id: int) -> tuple[Provider, list[Rating], float, int]:
    provider = db.get(Provider, provider_id)
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")

    rows = list(
        db.execute(
            select(Rating)
            .join(Booking, Rating.booking_id == Booking.booking_id)
            .where(
                Booking.provider_id == provider_id,
                Rating.from_role == RatingFrom.CUSTOMER,
            )
            .options(joinedload(Rating.from_user))
            .order_by(Rating.created_at.desc())
        ).scalars().all()
    )
    average = round(sum(r.rating for r in rows) / len(rows), 2) if rows else 0.0
    return provider, rows, average, len(rows)
