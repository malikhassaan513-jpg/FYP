"""OTP endpoints (spec §4.5, §7)."""
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import require_customer, require_provider
from app.core.rate_limit import rate_limit
from app.models import User
from app.schemas.otp import (
    OTPDeliveryOption,
    OTPDisplayResponse,
    OTPOptionsResponse,
    OTPSendRequest,
    OTPSendResponse,
    OTPVerifyRequest,
    OTPVerifyResponse,
)
from app.services import otp_service

router = APIRouter(prefix="/otp", tags=["OTP"])


def _customer(user: User):
    if user.customer is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer profile missing")
    return user.customer


def _display(record, code: str) -> OTPDisplayResponse:
    return OTPDisplayResponse(
        booking_id=record.booking_id,
        code=code,
        expires_at=record.expires_at,
        attempts_remaining=max(0, settings.otp_max_attempts - record.attempt_count),
    )


@router.get("/{booking_id}", response_model=OTPDisplayResponse)
def display_otp(
    booking_id: int,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
) -> OTPDisplayResponse:
    record, code = otp_service.get_display(db, _customer(user), booking_id)
    return _display(record, code)


@router.get("/{booking_id}/options", response_model=OTPOptionsResponse)
def otp_delivery_options(
    booking_id: int,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
) -> OTPOptionsResponse:
    """Step 1: show the customer both channels and whether each is usable."""
    options = otp_service.delivery_options(db, _customer(user), booking_id)
    return OTPOptionsResponse(
        booking_id=booking_id,
        options=[OTPDeliveryOption(**option) for option in options],
    )


@router.post("/{booking_id}/send", response_model=OTPSendResponse)
def send_otp(
    booking_id: int,
    payload: OTPSendRequest,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
) -> OTPSendResponse:
    """Step 2: dispatch the existing code via the channel the customer picked."""
    record, destination, provider = otp_service.send_to_channel(
        db, _customer(user), booking_id, payload.channel
    )
    return OTPSendResponse(
        booking_id=booking_id,
        channel=payload.channel,
        destination=destination,
        provider=provider,
        sent=True,
        sent_at=record.sent_at,
        expires_at=record.expires_at,
        message=f"OTP sent via {payload.channel}.",
    )


@router.post("/{booking_id}/regenerate", response_model=OTPDisplayResponse)
def regenerate_otp(
    booking_id: int,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
) -> OTPDisplayResponse:
    record, code = otp_service.regenerate(db, _customer(user), booking_id)
    return _display(record, code)


@router.post("/{booking_id}/verify", response_model=OTPVerifyResponse, dependencies=[Depends(rate_limit("otp-verify", 10, 60))])
def verify_otp(
    booking_id: int,
    payload: OTPVerifyRequest,
    user: User = Depends(require_provider),
    db: Session = Depends(get_db),
) -> OTPVerifyResponse:
    booking = otp_service.verify(db, user, booking_id, payload.code)
    return OTPVerifyResponse(
        booking_id=booking.booking_id,
        verified=True,
        booking_status=booking.booking_status.value,
        complaint_status=booking.service_request.complaint.status.value,
        message="OTP verified. Completion confirmed.",
    )
