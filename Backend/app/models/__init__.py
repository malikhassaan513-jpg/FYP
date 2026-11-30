"""Reusable column helpers for ORM models."""
import enum

from sqlalchemy import Enum as SAEnum


def enum_column(enum_cls: type[enum.Enum], *, length: int = 30) -> SAEnum:
    """Portable string-backed enum column.

    Stores the enum *values* (not names) in a VARCHAR so the schema works
    identically on SQLite (dev) and PostgreSQL (production) without native
    database enum types — which simplifies migrations later.
    """
    return SAEnum(
        enum_cls,
        native_enum=False,
        length=length,
        validate_strings=True,
        values_callable=lambda e: [m.value for m in e],
    )


# Import every model so SQLAlchemy registers all tables on Base.metadata.
from app.models.user import User, UserRole, UserStatus  # noqa: E402
from app.models.customer import Customer  # noqa: E402
from app.models.complaint import Complaint, ComplaintStatus  # noqa: E402
from app.models.ai_analysis import AIAnalysis  # noqa: E402
from app.models.complaint_status_history import ComplaintStatusHistory  # noqa: E402
from app.models.password_reset import PasswordResetToken  # noqa: E402
from app.models.provider import Provider, ProviderAvailability, ProviderVerification  # noqa: E402
from app.models.service_request import ServiceRequest, ServiceRequestStatus  # noqa: E402
from app.models.provider_assignment import ProviderAssignment, AssignmentStatus  # noqa: E402
from app.models.booking import Booking, BookingStatus  # noqa: E402
from app.models.otp_verification import OTPChannel, OTPVerification  # noqa: E402
from app.models.rating import Rating, RatingFrom  # noqa: E402
from app.models.notification import Notification, NotificationType  # noqa: E402
from app.models.complaint_reference_counter import ComplaintReferenceCounter  # noqa: E402
from app.models.refresh_token import RefreshToken  # noqa: E402

__all__ = [
    "enum_column",
    "User",
    "UserRole",
    "UserStatus",
    "Customer",
    "Complaint",
    "ComplaintStatus",
    "AIAnalysis",
    "ComplaintStatusHistory",
    "PasswordResetToken",
    "Provider",
    "ProviderAvailability",
    "ProviderVerification",
    "ServiceRequest",
    "ServiceRequestStatus",
    "ProviderAssignment",
    "AssignmentStatus",
    "Booking",
    "BookingStatus",
    "OTPChannel",
    "OTPVerification",
    "Rating",
    "RatingFrom",
    "Notification",
    "NotificationType",
    "ComplaintReferenceCounter",
    "RefreshToken",
]
