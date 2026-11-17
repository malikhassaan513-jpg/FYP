"""One-time completion code per booking (spec §7, §22).

Security model
--------------
* The 6-digit code is **never stored in plain text** — only its SHA-256
  hash is persisted (``otp_hash``).
* The code is derived deterministically from the booking id + a nonce using
  HMAC-SHA256 with the application secret. This lets the customer's own API
  call re-display the code ("OTP Display" screen) without keeping plaintext
  at rest. Regeneration simply bumps ``nonce``.
"""
import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models import enum_column
from app.models.user import utcnow

if TYPE_CHECKING:
    from app.models.booking import Booking


class OTPChannel(str, enum.Enum):
    EMAIL = "email"
    SMS = "sms"


class OTPVerification(Base):
    __tablename__ = "otp_verifications"

    otp_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.booking_id", ondelete="CASCADE"),
        unique=True,  # one OTP row per booking (spec §4 / DB constraints)
        index=True,
        nullable=False,
    )
    otp_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # Bumped on regeneration so an old code can never be re-derived.
    nonce: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Last channel the customer chose for dispatch + basic delivery auditing.
    delivery_channel: Mapped[OTPChannel | None] = mapped_column(
        enum_column(OTPChannel, length=10), nullable=True
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    send_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    booking: Mapped["Booking"] = relationship()
