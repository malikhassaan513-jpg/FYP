"""Provider assignment model (spec §22)."""
import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models import enum_column
from app.models.user import utcnow

if TYPE_CHECKING:
    from app.models.provider import Provider
    from app.models.service_request import ServiceRequest


class AssignmentStatus(str, enum.Enum):
    SUGGESTED = "suggested"
    SELECTED = "selected"
    REJECTED = "rejected"
    EXPIRED = "expired"


class ProviderAssignment(Base):
    __tablename__ = "provider_assignments"

    assignment_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("service_requests.request_id", ondelete="CASCADE"), index=True, nullable=False
    )
    provider_id: Mapped[int] = mapped_column(
        ForeignKey("providers.provider_id", ondelete="CASCADE"), index=True, nullable=False
    )
    match_score: Mapped[float] = mapped_column(Float, nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[AssignmentStatus] = mapped_column(
        enum_column(AssignmentStatus, length=20), nullable=False, default=AssignmentStatus.SUGGESTED
    )
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    service_request: Mapped["ServiceRequest"] = relationship()
    provider: Mapped["Provider"] = relationship()
