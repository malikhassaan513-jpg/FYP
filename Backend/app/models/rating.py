"""Two-way ratings after OTP-verified completion (spec §4.6, §22)."""
import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models import enum_column
from app.models.user import utcnow

if TYPE_CHECKING:
    from app.models.booking import Booking
    from app.models.user import User


class RatingFrom(str, enum.Enum):
    CUSTOMER = "customer"
    PROVIDER = "provider"


class Rating(Base):
    __tablename__ = "ratings"
    __table_args__ = (
        # One rating per side per booking (spec §4.6).
        UniqueConstraint("booking_id", "from_role", name="uq_ratings_booking_from"),
        CheckConstraint("rating >= 1 AND rating <= 5", name="ck_ratings_range"),
    )

    rating_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.booking_id", ondelete="CASCADE"), index=True, nullable=False
    )
    from_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), index=True, nullable=False
    )
    # "customer" | "provider" — also the uniqueness key per booking.
    from_role: Mapped[RatingFrom] = mapped_column(enum_column(RatingFrom, length=20), nullable=False)
    # Nullable: seeded providers may not have a linked login account.
    to_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), index=True, nullable=True
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    booking: Mapped["Booking"] = relationship()
    from_user: Mapped["User"] = relationship(foreign_keys=[from_user_id])
    to_user: Mapped["User | None"] = relationship(foreign_keys=[to_user_id])
