"""Per-year complaint reference counter used for sequence-like reference generation."""
from sqlalchemy import Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ComplaintReferenceCounter(Base):
    __tablename__ = "complaint_reference_counters"

    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
