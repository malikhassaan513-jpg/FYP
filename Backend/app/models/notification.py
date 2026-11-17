"""In-app notifications (spec §4.7, §22).

FYP scope uses DB rows + polling; push (FCM) can be layered on later.
"""
import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models import enum_column
from app.models.user import utcnow

if TYPE_CHECKING:
    from app.models.booking import Booking
    from app.models.user import User


class NotificationType(str, enum.Enum):
    BOOKING = "booking"
    OTP = "otp"
    RATING = "rating"
    SYSTEM = "system"


class Notification(Base):
    __tablename__ = "notifications"

    notification_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), index=True, nullable=False
    )
    booking_id: Mapped[int | None] = mapped_column(
        ForeignKey("bookings.booking_id", ondelete="CASCADE"), index=True, nullable=True
    )
    type: Mapped[NotificationType] = mapped_column(
        enum_column(NotificationType, length=20), nullable=False, default=NotificationType.SYSTEM
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped["User"] = relationship()
    booking: Mapped["Booking | None"] = relationship()
