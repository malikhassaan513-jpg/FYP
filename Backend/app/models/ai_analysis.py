"""Audit record of each AI classification run (spec §22)."""
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.user import utcnow

if TYPE_CHECKING:
    from app.models.complaint import Complaint


class AIAnalysis(Base):
    __tablename__ = "ai_analysis"

    analysis_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.complaint_id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    sub_issue: Mapped[str] = mapped_column(String(80), nullable=False)
    priority: Mapped[str] = mapped_column(String(10), nullable=False)
    # Real model probability — stored for admin/ML analytics only, never shown to end users (spec §20)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    model_version: Mapped[str] = mapped_column(String(50), nullable=False)
    analyzed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    complaint: Mapped["Complaint"] = relationship(back_populates="ai_analysis")
