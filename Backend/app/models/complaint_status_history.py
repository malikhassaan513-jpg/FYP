"""Audit trail of every complaint status change (spec §22 status flow)."""
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.complaint import ComplaintStatus
from app.models.user import utcnow

if TYPE_CHECKING:
    from app.models.complaint import Complaint


class ComplaintStatusHistory(Base):
    __tablename__ = "complaint_status_history"

    history_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.complaint_id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[ComplaintStatus] = mapped_column(String(30), nullable=False)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    complaint: Mapped["Complaint"] = relationship(back_populates="status_history")
