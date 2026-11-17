"""Service request model (spec §22)."""
import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models import enum_column
from app.models.user import utcnow

if TYPE_CHECKING:
    from app.models.complaint import Complaint
    from app.models.customer import Customer


class ServiceRequestStatus(str, enum.Enum):
    PENDING = "PENDING"
    FINDING_PROVIDER = "FINDING_PROVIDER"
    WAITING_FOR_PROVIDER = "WAITING_FOR_PROVIDER"
    ASSIGNED = "ASSIGNED"
    CANCELLED = "CANCELLED"


class ServiceRequest(Base):
    __tablename__ = "service_requests"

    request_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.complaint_id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.customer_id", ondelete="CASCADE"), index=True, nullable=False
    )
    service_type: Mapped[str] = mapped_column(String(30), nullable=False)
    priority: Mapped[str | None] = mapped_column(String(10), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[ServiceRequestStatus] = mapped_column(
        enum_column(ServiceRequestStatus, length=30), nullable=False, default=ServiceRequestStatus.FINDING_PROVIDER
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    complaint: Mapped["Complaint"] = relationship()
    customer: Mapped["Customer"] = relationship()
