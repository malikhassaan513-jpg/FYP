"""Booking model (spec §22)."""
import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models import enum_column
from app.models.user import utcnow

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.provider import Provider
    from app.models.service_request import ServiceRequest


class BookingStatus(str, enum.Enum):
    BOOKING_PENDING = "BOOKING_PENDING"
    BOOKING_ACCEPTED = "BOOKING_ACCEPTED"
    PROVIDER_ON_THE_WAY = "PROVIDER_ON_THE_WAY"
    WORK_IN_PROGRESS = "WORK_IN_PROGRESS"
    WAITING_FOR_OTP = "WAITING_FOR_OTP"
    COMPLETION_VERIFIED = "COMPLETION_VERIFIED"
    RATING_PENDING = "RATING_PENDING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class Booking(Base):
    __tablename__ = "bookings"

    booking_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("service_requests.request_id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.customer_id", ondelete="CASCADE"), index=True, nullable=False
    )
    provider_id: Mapped[int] = mapped_column(
        ForeignKey("providers.provider_id", ondelete="CASCADE"), index=True, nullable=False
    )
    booking_status: Mapped[BookingStatus] = mapped_column(
        enum_column(BookingStatus, length=30), nullable=False, default=BookingStatus.BOOKING_PENDING
    )
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    service_request: Mapped["ServiceRequest"] = relationship()
    customer: Mapped["Customer"] = relationship()
    provider: Mapped["Provider"] = relationship()
