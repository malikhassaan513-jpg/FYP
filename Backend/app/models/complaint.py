"""Complaints and their status enum (spec §14, §22)."""
import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models import enum_column
from app.models.user import utcnow

if TYPE_CHECKING:
    from app.models.ai_analysis import AIAnalysis
    from app.models.complaint_status_history import ComplaintStatusHistory
    from app.models.customer import Customer


class ComplaintStatus(str, enum.Enum):
    SUBMITTED = "SUBMITTED"
    ANALYZING = "ANALYZING"
    CLASSIFIED = "CLASSIFIED"
    LOCATION_REQUIRED = "LOCATION_REQUIRED"
    FINDING_PROVIDER = "FINDING_PROVIDER"
    PROVIDER_SELECTION = "PROVIDER_SELECTION"
    BOOKING_PENDING = "BOOKING_PENDING"
    BOOKING_ACCEPTED = "BOOKING_ACCEPTED"
    PROVIDER_ON_THE_WAY = "PROVIDER_ON_THE_WAY"
    WORK_IN_PROGRESS = "WORK_IN_PROGRESS"
    WAITING_FOR_OTP = "WAITING_FOR_OTP"
    COMPLETION_VERIFIED = "COMPLETION_VERIFIED"
    RATING_PENDING = "RATING_PENDING"
    COMPLETED = "COMPLETED"
    WAITING_FOR_PROVIDER = "WAITING_FOR_PROVIDER"


class Complaint(Base):
    __tablename__ = "complaints"
    __table_args__ = (
        Index(
            "uq_active_complaint_per_customer",
            "customer_id",
            unique=True,
            sqlite_where=text("status != 'COMPLETED'"),
            postgresql_where=text("status != 'COMPLETED'"),
        ),
    )
    __table_args__ = (UniqueConstraint("reference_no", name="uq_complaints_reference_no"),)

    complaint_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # Human-readable reference shown to users, e.g. C-2026-00042 (assigned in the service layer).
    reference_no: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.customer_id", ondelete="CASCADE"), index=True, nullable=False
    )
    complaint_text_urdu: Mapped[str] = mapped_column(Text, nullable=False)
    # Filled from the confirmed AI result (spec §5)
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sub_issue: Mapped[str | None] = mapped_column(String(80), nullable=True)
    priority: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # Location selection (spec §10): free-text area/zone + coordinates for distance
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[ComplaintStatus] = mapped_column(
        enum_column(ComplaintStatus, length=30), nullable=False, default=ComplaintStatus.SUBMITTED, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    customer: Mapped["Customer"] = relationship(back_populates="complaints")
    ai_analysis: Mapped["AIAnalysis | None"] = relationship(
        back_populates="complaint", uselist=False, cascade="all, delete-orphan"
    )
    status_history: Mapped[list["ComplaintStatusHistory"]] = relationship(
        back_populates="complaint",
        cascade="all, delete-orphan",
        order_by="ComplaintStatusHistory.changed_at",
    )
