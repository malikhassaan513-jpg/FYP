"""Admin business logic: dashboard, management and analytics."""
from collections import Counter
from datetime import datetime, timedelta, timezone

from app.core.config import settings

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Booking,
    BookingStatus,
    Complaint,
    ComplaintStatus,
    Customer,
    Provider,
    ProviderAvailability,
    ProviderVerification,
    Rating,
    ServiceRequest,
    ServiceRequestStatus,
    User,
    UserRole,
    UserStatus,
)
from app.services import booking_service


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _count(db: Session, model, *where) -> int:
    stmt = select(func.count()).select_from(model)
    if where:
        stmt = stmt.where(*where)
    return db.execute(stmt).scalar_one()


# --- Dashboard ---------------------------------------------------------------

def dashboard(db: Session) -> dict:
    providers = db.execute(select(Provider.availability_status, func.count()).group_by(Provider.availability_status)).all()
    verification = db.execute(
        select(Provider.verification_status, func.count()).group_by(Provider.verification_status)
    ).all()
    service_types = db.execute(
        select(Provider.service_type, func.count()).group_by(Provider.service_type)
    ).all()
    complaint_statuses = db.execute(
        select(Complaint.status, func.count()).group_by(Complaint.status)
    ).all()

    return {
        "total_customers": _count(db, Customer),
        "total_providers": _count(db, Provider),
        "total_complaints": _count(db, Complaint),
        "open_complaints": _count(db, Complaint, Complaint.status != ComplaintStatus.COMPLETED),
        "active_bookings": _count(db, Booking, Booking.booking_status.in_(booking_service.ACTIVE_BOOKING_STATUSES)),
        "waiting_requests": _count(
            db, ServiceRequest, ServiceRequest.status == ServiceRequestStatus.WAITING_FOR_PROVIDER
        ),
        "providers_by_availability": {s.value: n for s, n in providers},
        "providers_by_verification": {s.value: n for s, n in verification},
        "providers_by_service_type": {s: n for s, n in service_types},
        "complaints_by_status": {s.value: n for s, n in complaint_statuses},
    }


# --- Complaints --------------------------------------------------------------

def _sla_hours(priority: str | None) -> int:
    p = (priority or "").strip().lower()
    if p == "high":
        return int(getattr(settings, "sla_high_hours", 2))
    if p == "medium":
        return int(getattr(settings, "sla_medium_hours", 24))
    if p == "low":
        return int(getattr(settings, "sla_low_hours", 72))
    return int(getattr(settings, "sla_low_hours", 72))


def _is_overdue(complaint: Complaint, now: datetime | None = None) -> bool:
    now = now or _now()
    if complaint.status == ComplaintStatus.COMPLETED:
        return False
    created = _as_utc(complaint.created_at)
    threshold = timedelta(hours=_sla_hours(complaint.priority))
    return now - created > threshold


def list_complaints(
    db: Session,
    *,
    status_filter: ComplaintStatus | None = None,
    category: str | None = None,
    priority: str | None = None,
    overdue: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[int, list[dict]]:
    conditions = []
    if status_filter is not None:
        conditions.append(Complaint.status == status_filter)
    if category:
        conditions.append(Complaint.category == category)
    if priority:
        conditions.append(Complaint.priority == priority)

    stmt_base = (
        select(Complaint, User.name)
        .join(Customer, Complaint.customer_id == Customer.customer_id)
        .join(User, Customer.user_id == User.user_id)
    )
    if conditions:
        stmt_base = stmt_base.where(*conditions)

    # Overdue depends on priority+created_at; compute in Python for correctness across DBs.
    if overdue is None:
        total = _count(db, Complaint, *conditions)
        stmt = stmt_base.order_by(Complaint.created_at.desc()).limit(limit).offset(offset)
        rows = db.execute(stmt).all()
    else:
        rows_all = db.execute(stmt_base.order_by(Complaint.created_at.desc())).all()
        now = _now()
        filtered = [(c, n) for c, n in rows_all if _is_overdue(c, now) is bool(overdue)]
        total = len(filtered)
        rows = filtered[offset : offset + limit]

    now = _now()
    items = [
        {
            "complaint_id": complaint.complaint_id,
            "reference_no": complaint.reference_no,
            "customer_name": customer_name,
            "category": complaint.category,
            "sub_issue": complaint.sub_issue,
            "priority": complaint.priority,
            "status": complaint.status.value,
            "location": complaint.location,
            "created_at": complaint.created_at,
            "overdue": _is_overdue(complaint, now),
        }
        for complaint, customer_name in rows
    ]
    return total, items


def complaint_report_rows(db: Session) -> list[dict]:
    stmt = (
        select(Complaint, User.name)
        .join(Customer, Complaint.customer_id == Customer.customer_id)
        .join(User, Customer.user_id == User.user_id)
        .order_by(Complaint.created_at.desc())
    )
    return [
        {
            "reference_no": complaint.reference_no or "",
            "customer": customer_name or "",
            "category": complaint.category or "",
            "sub_issue": complaint.sub_issue or "",
            "priority": complaint.priority or "",
            "status": complaint.status.value,
            "location": complaint.location or "",
            "created_at": _as_utc(complaint.created_at).isoformat(),
        }
        for complaint, customer_name in db.execute(stmt).all()
    ]


# --- Providers ---------------------------------------------------------------

def list_providers(
    db: Session,
    *,
    verification: ProviderVerification | None = None,
    availability: ProviderAvailability | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[int, list[Provider]]:
    conditions = []
    if verification is not None:
        conditions.append(Provider.verification_status == verification)
    if availability is not None:
        conditions.append(Provider.availability_status == availability)

    total = _count(db, Provider, *conditions)
    stmt = select(Provider).order_by(Provider.provider_id).limit(limit).offset(offset)
    if conditions:
        stmt = stmt.where(*conditions)
    return total, list(db.execute(stmt).scalars().all())


def update_provider(
    db: Session,
    provider_id: int,
    *,
    verification: ProviderVerification | None,
    availability: ProviderAvailability | None,
) -> Provider:
    if verification is None and availability is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide verification_status and/or availability_status",
        )
    provider = db.get(Provider, provider_id)
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")

    was_available = provider.availability_status == ProviderAvailability.AVAILABLE
    if verification is not None:
        provider.verification_status = verification
        # Rejected providers are removed from matching immediately.
        if verification == ProviderVerification.REJECTED:
            provider.availability_status = ProviderAvailability.OFFLINE
    if availability is not None:
        provider.availability_status = availability

    became_available = (
        not was_available and provider.availability_status == ProviderAvailability.AVAILABLE
    )
    if became_available:
        from app.services.matching_service import requeue_waiting_for_service

        requeue_waiting_for_service(db, provider.service_type)

    db.commit()
    db.refresh(provider)
    return provider


# --- Users -------------------------------------------------------------------

def list_users(
    db: Session,
    *,
    role: UserRole | None = None,
    status_filter: UserStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[int, list[User]]:
    conditions = []
    if role is not None:
        conditions.append(User.role == role)
    if status_filter is not None:
        conditions.append(User.status == status_filter)

    total = _count(db, User, *conditions)
    stmt = select(User).order_by(User.user_id).limit(limit).offset(offset)
    if conditions:
        stmt = stmt.where(*conditions)
    return total, list(db.execute(stmt).scalars().all())


def set_user_status(db: Session, admin: User, user_id: int, new_status: UserStatus) -> User:
    if admin.user_id == user_id and new_status != UserStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You cannot deactivate your own admin account",
        )

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.role == UserRole.ADMIN and new_status != UserStatus.ACTIVE:
        active_admins = _count(db, User, User.role == UserRole.ADMIN, User.status == UserStatus.ACTIVE)
        if active_admins <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot deactivate the last active admin",
            )

    user.status = new_status
    db.commit()
    db.refresh(user)
    return user


# --- Analytics ---------------------------------------------------------------

def service_analytics(db: Session) -> dict:
    today = _now().date()
    start = today - timedelta(days=13)

    recent = db.execute(select(Complaint.created_at)).scalars().all()
    per_day: Counter[str] = Counter()
    for created_at in recent:
        day = _as_utc(created_at).date()
        if day >= start:
            per_day[day.isoformat()] += 1

    complaints_last_14_days = [
        {"date": (start + timedelta(days=i)).isoformat(), "count": per_day[(start + timedelta(days=i)).isoformat()]}
        for i in range(14)
    ]

    priority_rows = db.execute(
        select(Complaint.priority, func.count()).group_by(Complaint.priority)
    ).all()
    complaints_by_priority = {(p or "unknown"): n for p, n in priority_rows}

    category_rows = db.execute(
        select(Complaint.category, func.count()).group_by(Complaint.category)
    ).all()
    complaints_by_category = {(c or "unknown"): n for c, n in category_rows}

    completed = db.execute(
        select(Booking.requested_at, Booking.completed_at).where(
            Booking.booking_status == BookingStatus.COMPLETED,
            Booking.completed_at.isnot(None),
        )
    ).all()
    durations = [
        (_as_utc(done) - _as_utc(started)).total_seconds() / 60.0
        for started, done in completed
        if started is not None and done is not None
    ]

    rating_count, rating_avg = db.execute(
        select(func.count(), func.avg(Rating.rating))
    ).one()

    ratings_distribution = {str(star): 0 for star in range(1, 6)}
    for star, count in db.execute(
        select(Rating.rating, func.count()).group_by(Rating.rating)
    ).all():
        ratings_distribution[str(star)] = count

    return {
        "complaints_last_14_days": complaints_last_14_days,
        "complaints_by_priority": complaints_by_priority,
        "complaints_by_category": complaints_by_category,
        "completed_bookings": len(durations),
        "avg_completion_minutes": round(sum(durations) / len(durations), 2) if durations else None,
        "ratings_count": rating_count or 0,
        "ratings_average": round(float(rating_avg), 2) if rating_avg is not None else None,
        "ratings_distribution": ratings_distribution,
    }
