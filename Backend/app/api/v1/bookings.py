"""Booking lifecycle endpoints (spec §4.4).

Customer creates/cancels/tracks a booking; the assigned provider accepts,
rejects, travels, starts and finishes the work.
"""
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_customer, require_provider
from app.models import User
from app.schemas.booking import ActiveBookingResponse, BookingActionResponse, BookingCreateRequest, BookingOut
from app.services import booking_service

router = APIRouter(prefix="/bookings", tags=["Bookings"])


def _customer(user: User):
    if user.customer is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer profile missing")
    return user.customer


def _out(booking) -> BookingOut:
    return BookingOut(**booking_service.booking_payload(booking))


def _action(booking, message: str) -> BookingActionResponse:
    return BookingActionResponse(**booking_service.booking_payload(booking), message=message)


@router.post("", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def create_booking(
    payload: BookingCreateRequest,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
) -> BookingOut:
    booking = booking_service.book_provider(db, _customer(user), payload.complaint_id, payload.provider_id)
    return _out(booking)


@router.get("/active", response_model=ActiveBookingResponse)
def active_booking(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ActiveBookingResponse:
    booking, role = booking_service.get_active_booking(db, user)
    return ActiveBookingResponse(
        has_active_booking=booking is not None,
        role=role,
        booking=_out(booking) if booking is not None else None,
    )


@router.get("/history", response_model=list[BookingOut])
def booking_history(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BookingOut]:
    return [_out(b) for b in booking_service.get_booking_history(db, user)]


@router.get("/{booking_id}", response_model=BookingOut)
def booking_detail(
    booking_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BookingOut:
    return _out(booking_service.get_booking(db, user, booking_id))


# --- Provider actions --------------------------------------------------------

@router.post("/{booking_id}/accept", response_model=BookingActionResponse)
def accept(
    booking_id: int,
    user: User = Depends(require_provider),
    db: Session = Depends(get_db),
) -> BookingActionResponse:
    booking = booking_service.accept_booking(db, user, booking_id)
    return _action(booking, "Booking accepted. The customer's OTP is now available.")


@router.post("/{booking_id}/reject", response_model=BookingActionResponse)
def reject(
    booking_id: int,
    user: User = Depends(require_provider),
    db: Session = Depends(get_db),
) -> BookingActionResponse:
    booking = booking_service.reject_booking(db, user, booking_id)
    return _action(booking, "Booking rejected. The complaint was re-queued for matching.")


@router.post("/{booking_id}/on-the-way", response_model=BookingActionResponse)
def on_the_way(
    booking_id: int,
    user: User = Depends(require_provider),
    db: Session = Depends(get_db),
) -> BookingActionResponse:
    booking = booking_service.mark_on_the_way(db, user, booking_id)
    return _action(booking, "Marked as on the way.")


@router.post("/{booking_id}/start-work", response_model=BookingActionResponse)
def start_work(
    booking_id: int,
    user: User = Depends(require_provider),
    db: Session = Depends(get_db),
) -> BookingActionResponse:
    booking = booking_service.start_work(db, user, booking_id)
    return _action(booking, "Work started.")


@router.post("/{booking_id}/work-done", response_model=BookingActionResponse)
def work_done(
    booking_id: int,
    user: User = Depends(require_provider),
    db: Session = Depends(get_db),
) -> BookingActionResponse:
    booking = booking_service.work_done(db, user, booking_id)
    return _action(booking, "Work marked done — waiting for the customer's OTP.")


# --- Customer action ---------------------------------------------------------

@router.post("/{booking_id}/cancel", response_model=BookingActionResponse)
def cancel(
    booking_id: int,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
) -> BookingActionResponse:
    booking = booking_service.cancel_booking(db, _customer(user), booking_id)
    return _action(booking, "Booking cancelled. The complaint was re-queued for matching.")
