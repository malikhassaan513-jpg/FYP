"""OTP generation, display, verification and regeneration (spec §7).

The 6-digit code is derived with HMAC-SHA256 from the booking id + nonce and
the application secret, so only its SHA-256 hash is stored at rest. The
customer's own API call can re-derive the code without keeping plaintext in
the database.
"""
import hashlib
import hmac
import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.core.security import hash_token
from app.core.state_machine import can_transition
from app.models import (
    Booking,
    BookingStatus,
    Complaint,
    ComplaintStatus,
    ComplaintStatusHistory,
    Customer,
    NotificationType,
    OTPChannel,
    OTPVerification,
    ProviderAvailability,
    ServiceRequest,
)
from app.services import email_service, notification_service, provider_service, sms_service

logger = logging.getLogger("fyp.otp")

# Statuses in which the customer is allowed to read their code.
_DISPLAY_STATUSES = (
    BookingStatus.BOOKING_ACCEPTED,
    BookingStatus.PROVIDER_ON_THE_WAY,
    BookingStatus.WORK_IN_PROGRESS,
    BookingStatus.WAITING_FOR_OTP,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    """SQLite returns naive datetimes — treat them as UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _expiry() -> datetime:
    return _now() + timedelta(minutes=settings.otp_expire_minutes)


def _code_for(booking_id: int, nonce: int) -> str:
    digest = hmac.new(
        settings.secret_key.encode("utf-8"),
        f"otp:{booking_id}:{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{int(digest, 16) % 1_000_000:06d}"


def _mask_email(email: str) -> str:
    local, sep, domain = email.partition("@")
    if not sep:
        return "***"
    visible = local[0] if local else ""
    return f"{visible}***@{domain}"


def _mask_phone(phone: str) -> str:
    value = phone.strip()
    if len(value) <= 6:
        return "*" * len(value)
    return f"{value[:3]}{'*' * (len(value) - 6)}{value[-3:]}"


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


def _load_otp(db: Session, booking_id: int) -> OTPVerification | None:
    return db.execute(
        select(OTPVerification).where(OTPVerification.booking_id == booking_id)
    ).scalars().first()


def create_for_booking(db: Session, booking: Booking) -> OTPVerification:
    """Create (or refresh) the single OTP row for a booking. Called on accept."""
    record = _load_otp(db, booking.booking_id)
    if record is None:
        record = OTPVerification(
            booking_id=booking.booking_id,
            nonce=0,
            otp_hash="",
            expires_at=_expiry(),
        )
        db.add(record)
    else:
        record.nonce += 1
        record.attempt_count = 0
        record.verified = False
        record.verified_at = None
        record.expires_at = _expiry()

    record.delivery_channel = None
    record.sent_at = None
    record.send_count = 0
    record.otp_hash = hash_token(_code_for(booking.booking_id, record.nonce))
    db.flush()
    return record


def refresh_expiry_if_expired(db: Session, booking_id: int) -> None:
    """Extend the window when work finishes after the original expiry.

    The code itself is unchanged (still generated once at acceptance).
    """
    record = _load_otp(db, booking_id)
    if record is None or record.verified:
        return
    if _as_utc(record.expires_at) <= _now():
        record.expires_at = _expiry()


def _require_record(db: Session, booking_id: int) -> OTPVerification:
    record = _load_otp(db, booking_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="OTP has not been generated for this booking yet",
        )
    return record


def get_display(db: Session, customer: Customer, booking_id: int) -> tuple[OTPVerification, str]:
    """Customer-only: return the plain code for their own booking."""
    booking = _load_booking(db, booking_id)
    if booking.customer_id != customer.customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.booking_status not in _DISPLAY_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"OTP is not available while booking is {booking.booking_status.value}",
        )
    record = _require_record(db, booking.booking_id)
    if record.verified:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="OTP has already been verified")
    return record, _code_for(booking.booking_id, record.nonce)


def delivery_options(
    db: Session, customer: Customer, booking_id: int
) -> list[dict[str, str | bool]]:
    """Return both channels (email + sms) with masked destinations.

    The customer picks one channel in the UI, then calls :func:`send_to_channel`.
    ``available`` is false when the account has no email/phone on file.
    """
    get_display(db, customer, booking_id)  # validates ownership + booking state
    user = customer.user
    email = user.email
    phone = user.phone
    return [
        {
            "channel": OTPChannel.EMAIL.value,
            "destination": _mask_email(email) if email else "",
            "available": bool(email),
        },
        {
            "channel": OTPChannel.SMS.value,
            "destination": _mask_phone(phone) if phone else "",
            "available": bool(phone),
        },
    ]


def send_to_channel(
    db: Session, customer: Customer, booking_id: int, channel: str
) -> tuple[OTPVerification, str, str]:
    """Dispatch the current code via the customer's chosen channel.

    Returns ``(record, masked_destination, provider_label)``. Only the hash is
    stored; the plain code exists just long enough to hand it to SMTP/Twilio.
    """
    record, code = get_display(db, customer, booking_id)
    if record.send_count >= settings.otp_max_sends:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "OTP_SEND_LIMIT",
                "message": "This OTP has been sent too many times. Regenerate it and try again.",
            },
        )

    user = customer.user
    if channel == OTPChannel.EMAIL.value:
        if not user.email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "CHANNEL_UNAVAILABLE", "message": "No email address on this account."},
            )
        destination = _mask_email(user.email)
        try:
            provider = email_service.send_otp(
                user.email, code, settings.otp_expire_minutes
            )
        except Exception as exc:  # noqa: BLE001 - surfaces delivery failure as 502
            logger.exception("OTP email delivery failed for booking %s", booking_id)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={"code": "OTP_DELIVERY_FAILED", "message": "Could not send the email OTP."},
            ) from exc
    elif channel == OTPChannel.SMS.value:
        if not user.phone:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "CHANNEL_UNAVAILABLE", "message": "No phone number on this account."},
            )
        destination = _mask_phone(user.phone)
        try:
            provider = sms_service.send_otp(
                user.phone, code, settings.otp_expire_minutes
            )
        except sms_service.SMSDeliveryError as exc:
            logger.exception("OTP SMS delivery failed for booking %s", booking_id)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={"code": "OTP_DELIVERY_FAILED", "message": "Could not send the SMS OTP."},
            ) from exc
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_CHANNEL", "message": "Channel must be 'email' or 'sms'."},
        )

    record.delivery_channel = OTPChannel(channel)
    record.sent_at = _now()
    record.send_count += 1
    db.commit()
    db.refresh(record)
    return record, destination, provider


def regenerate(db: Session, customer: Customer, booking_id: int) -> tuple[OTPVerification, str]:
    """Customer can regenerate only when the code expired or is locked."""
    booking = _load_booking(db, booking_id)
    if booking.customer_id != customer.customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.booking_status != BookingStatus.WAITING_FOR_OTP:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="OTP can only be regenerated while waiting for OTP verification",
        )
    record = _require_record(db, booking.booking_id)
    if record.verified:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="OTP has already been verified")

    expired = _as_utc(record.expires_at) <= _now()
    locked = record.attempt_count >= settings.otp_max_attempts
    send_limited = record.send_count >= settings.otp_max_sends
    if not (expired or locked or send_limited):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Current OTP is still valid",
        )

    record.nonce += 1
    record.attempt_count = 0
    record.expires_at = _expiry()
    record.delivery_channel = None
    record.sent_at = None
    record.send_count = 0
    record.otp_hash = hash_token(_code_for(booking.booking_id, record.nonce))
    db.commit()
    db.refresh(record)
    return record, _code_for(booking.booking_id, record.nonce)


def verify(db: Session, user, booking_id: int, code: str) -> Booking:
    """Provider-only: verify the customer's code and complete the job."""
    provider = provider_service.get_provider_for_user(db, user)
    booking = _load_booking(db, booking_id)
    if booking.provider_id != provider.provider_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.booking_status != BookingStatus.WAITING_FOR_OTP:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"OTP verification is not expected while booking is {booking.booking_status.value}",
        )

    record = _require_record(db, booking.booking_id)
    if record.verified:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="OTP has already been verified")

    remaining = settings.otp_max_attempts - record.attempt_count
    if remaining <= 0:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail={
                "code": "OTP_LOCKED",
                "message": "Too many incorrect attempts. Ask the customer to regenerate the OTP.",
            },
        )
    if _as_utc(record.expires_at) <= _now():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "OTP_EXPIRED", "message": "OTP has expired; the customer can regenerate it."},
        )

    if not hmac.compare_digest(hash_token(code), record.otp_hash):
        record.attempt_count += 1
        db.commit()
        attempts_left = settings.otp_max_attempts - record.attempt_count
        if attempts_left <= 0:
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail={
                    "code": "OTP_LOCKED",
                    "message": "Too many incorrect attempts. Ask the customer to regenerate the OTP.",
                },
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "OTP_INVALID",
                "message": "Incorrect OTP.",
                "attempts_remaining": attempts_left,
            },
        )

    complaint = booking.service_request.complaint
    if not can_transition(complaint.status, ComplaintStatus.COMPLETION_VERIFIED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Illegal status transition: {complaint.status.value} -> COMPLETION_VERIFIED",
        )

    record.verified = True
    record.verified_at = _now()
    # Work is complete here; the rating window starts from this timestamp.
    booking.completed_at = booking.completed_at or _now()
    booking.booking_status = BookingStatus.COMPLETION_VERIFIED
    complaint.status = ComplaintStatus.COMPLETION_VERIFIED
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.complaint_id,
            status=complaint.status.value,
            note="Completion OTP verified",
        )
    )

    # Provider is free again and this job counts as completed (spec §9).
    became_available = provider.availability_status != ProviderAvailability.AVAILABLE
    provider.availability_status = ProviderAvailability.AVAILABLE
    provider.completed_jobs += 1
    if became_available:
        from app.services.matching_service import requeue_waiting_for_service
        requeue_waiting_for_service(db, provider.service_type)

    notification_service.create(
        db,
        complaint.customer.user_id,
        title="Completion verified",
        message="Your completion OTP was verified. Please rate the provider.",
        type=NotificationType.RATING,
        booking_id=booking.booking_id,
    )
    notification_service.create(
        db,
        provider.user_id,
        title="Job completed",
        message="The completion OTP was verified. You can now rate the customer.",
        type=NotificationType.RATING,
        booking_id=booking.booking_id,
    )

    db.commit()
    db.refresh(booking)
    return booking
