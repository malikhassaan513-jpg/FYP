"""Provider model (spec §8)."""
import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models import enum_column
from app.models.user import utcnow

if TYPE_CHECKING:
    from app.models.user import User


class ProviderAvailability(str, enum.Enum):
    AVAILABLE = "available"
    BUSY = "busy"
    OFFLINE = "offline"


class ProviderVerification(str, enum.Enum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class Provider(Base):
    __tablename__ = "providers"

    provider_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), unique=True, index=True, nullable=True
    )
    external_id: Mapped[str | None] = mapped_column(String(30), unique=True, index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    service_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)  # Plumbing/Electricity/Lighting
    skills: Mapped[str | None] = mapped_column(String(255), nullable=True)
    experience_years: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    service_area: Mapped[str | None] = mapped_column(String(255), nullable=True)
    service_zones: Mapped[str | None] = mapped_column(String(500), nullable=True)
    hourly_rate: Mapped[float] = mapped_column(Float, default=500.0, nullable=False)
    availability_status: Mapped[ProviderAvailability] = mapped_column(
        enum_column(ProviderAvailability, length=20), nullable=False, default=ProviderAvailability.AVAILABLE
    )
    rating_average: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    completed_jobs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    verification_status: Mapped[ProviderVerification] = mapped_column(
        enum_column(ProviderVerification, length=20), nullable=False, default=ProviderVerification.VERIFIED
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped["User | None"] = relationship()
