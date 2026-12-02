"""Provider matching, booking lifecycle and tracking.

Status transitions are validated against ``app.core.state_machine`` so the
complaint and booking rows can never drift apart. Provider-side actions require
the authenticated provider to own the booking.
"""
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.core.state_machine import can_transition
from app.models import (
    AssignmentStatus,
    Booking,
    BookingStatus,
    Complaint,
    ComplaintStatus,
    ComplaintStatusHistory,
    Customer,
    NotificationType,
    Provider,
    ProviderAssignment,
    ProviderAvailability,
    ProviderVerification,
    ServiceRequest,
    ServiceRequestStatus,
)
from app.services import matching_service, notification_service, otp_service, provider_service

# Booking states that still represent an ongoing job.
ACTIVE_BOOKING_STATUSES = (
    BookingStatus.BOOKING_PENDING,
    BookingStatus.BOOKING_ACCEPTED,
    BookingStatus.PROVIDER_ON_THE_WAY,
    BookingStatus.WORK_IN_PROGRESS,
    BookingStatus.WAITING_FOR_OTP,
    BookingStatus.COMPLETION_VERIFIED,
    BookingStatus.RATING_PENDING,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _load_booking(db: Session, booking_id: int) -> Booking:
    booking = db.execute(
        select(Booking)
        .where(Booking.booking_id == booking_id)
        .options(
            joinedload(Booking.service_request)
            .joinedload(ServiceRequest.complaint)
            .joinedload(Complaint.customer),
            joinedload(Booking.provider),
            joinedload(Booking.customer),
        )
    ).scalars().first()
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    return booking


def _transition(complaint: Complaint, target: ComplaintStatus, note: str | None = None) -> None:
    if not can_transition(complaint.status, target):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Illegal status transition: {complaint.status.value} -> {target.value}",
        )
    complaint.status = target


def _record_status(db: Session, complaint: Complaint, note: str) -> None:
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.complaint_id,
            status=complaint.status.value,
            note=note,
        )
    )


def _move_complaint(db: Session, booking: Booking, target: ComplaintStatus, note: str) -> None:
    complaint = booking.service_request.complaint
    _transition(complaint, target, note)
    _record_status(db, complaint, note)


def _notify_customer(db: Session, booking: Booking, title: str, message: str, kind: NotificationType) -> None:
    notification_service.create(
        db,
        booking.service_request.complaint.customer.user_id,
        title=title,
        message=message,
        type=kind,
        booking_id=booking.booking_id,
    )


def _notify_provider(db: Session, booking: Booking, title: str, message: str, kind: NotificationType) -> None:
    notification_service.create(
        db,
        booking.provider.user_id,
        title=title,
        message=message,
        type=kind,
        booking_id=booking.booking_id,
    )


def _mark_assignment(db: Session, request_id: int, provider_id: int, target: AssignmentStatus) -> None:
    assignment = db.execute(
        select(ProviderAssignment).where(
            ProviderAssignment.request_id == request_id,
            ProviderAssignment.provider_id == provider_id,
        )
    ).scalars().first()
    if assignment is not None:
        assignment.status = target


def _requeue_complaint(db: Session, booking: Booking, request: ServiceRequest, note: str) -> ComplaintStatus:
    """Send the complaint back to provider search after a reject/cancel."""
    remaining = db.execute(
        select(func.count())
        .select_from(Provider)
        .where(
            Provider.service_type == request.service_type,
            Provider.availability_status == ProviderAvailability.AVAILABLE,
            Provider.verification_status == ProviderVerification.VERIFIED,
            Provider.provider_id != booking.provider_id,
        )
    ).scalar_one()
    target = ComplaintStatus.FINDING_PROVIDER if remaining else ComplaintStatus.WAITING_FOR_PROVIDER
    _move_complaint(db, booking, target, note)
    request.status = (
        ServiceRequestStatus.FINDING_PROVIDER
        if remaining
        else ServiceRequestStatus.WAITING_FOR_PROVIDER
    )
    return target


# --- Matching ----------------------------------------------------------------

def _service_type_for(category: str | None) -> str:
    category = category or ""
    if "Light" in category:
        return "Lighting"
    if "Electric" in category:
        return "Electricity"
    return "Plumbing"


def get_providers_for_complaint(db: Session, customer: Customer, complaint_id: int):
    complaint = db.get(Complaint, complaint_id)
    if complaint is None or complaint.customer_id != customer.customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found")
    # Re-opening/refreshing the ranked list is allowed while selecting.
    if complaint.status not in (ComplaintStatus.FINDING_PROVIDER, ComplaintStatus.PROVIDER_SELECTION):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Providers can only be viewed while finding/selecting a provider",
        )

    service_type = _service_type_for(complaint.category)

    providers = db.execute(
        select(Provider).where(
            Provider.service_type == service_type,
            Provider.availability_status == ProviderAvailability.AVAILABLE,
            Provider.verification_status == ProviderVerification.VERIFIED,
        )
    ).scalars().all()

    ranked = matching_service.rank_providers(providers, complaint.latitude, complaint.longitude, complaint.location)

    request = db.execute(
        select(ServiceRequest).where(ServiceRequest.complaint_id == complaint.complaint_id)
    ).scalars().first()
    if request is None:
        request = ServiceRequest(
            complaint_id=complaint.complaint_id,
            customer_id=customer.customer_id,
            service_type=service_type,
            priority=complaint.priority,
            latitude=complaint.latitude,
            longitude=complaint.longitude,
            status=ServiceRequestStatus.FINDING_PROVIDER,
        )
        db.add(request)
        db.flush()
    else:
        request.status = ServiceRequestStatus.FINDING_PROVIDER

    # Keep one assignment row per (request, provider); refresh its score.
    existing = {
        a.provider_id: a
        for a in db.execute(
            select(ProviderAssignment).where(ProviderAssignment.request_id == request.request_id)
        ).scalars().all()
    }
    for item in ranked:
        provider = item["provider"]
        row = existing.get(provider.provider_id)
        if row is None:
            db.add(
                ProviderAssignment(
                    request_id=request.request_id,
                    provider_id=provider.provider_id,
                    match_score=item["match_score"],
                    distance_km=item["distance_km"],
                )
            )
        elif row.status == AssignmentStatus.SUGGESTED:
            row.match_score = item["match_score"]
            row.distance_km = item["distance_km"]

    if complaint.status == ComplaintStatus.FINDING_PROVIDER:
        _transition(complaint, ComplaintStatus.PROVIDER_SELECTION)
        _record_status(db, complaint, "Ranked providers returned to customer")

    db.commit()
    if not ranked:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No provider available within the selected area/radius",
        )
    return complaint, request, ranked, service_type


def get_provider_detail(db: Session, provider_id: int) -> Provider:
    provider = db.get(Provider, provider_id)
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
    return provider


# --- Customer booking --------------------------------------------------------

def _priority_rank_value(priority: str | None) -> int:
    return _PRIORITY_RANK.get(priority, 3)


def _ranked_provider_payloads(db, request: ServiceRequest) -> list[dict]:
    ranked = matching_service.rank_providers(db, request.request_id)
    out = []
    for item in ranked:
        prov = item["provider"]
        out.append(
            {
                "provider_id": prov.provider_id,
                "name": prov.name,
                "service_type": prov.service_type,
                "skills": prov.skills,
                "experience_years": prov.experience_years,
                "hourly_rate": prov.hourly_rate,
                "rating_average": prov.rating_average,
                "completed_jobs": prov.completed_jobs,
                "availability_status": prov.availability_status.value,
                "service_area": prov.service_area,
                "distance_km": item["distance_km"],
                "match_score": item["match_score"],
            }
        )
    return out


def book_provider(db: Session, customer: Customer, complaint_id: int, provider_id: int) -> Booking:
    customer_id = customer.customer_id
    complaint = db.get(Complaint, complaint_id)
    if complaint is None or complaint.customer_id != customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found")
    if complaint.status != ComplaintStatus.PROVIDER_SELECTION:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Fetch ranked providers before booking",
        )

    request = db.execute(
        select(ServiceRequest).where(ServiceRequest.complaint_id == complaint.complaint_id)
    ).scalars().first()
    if request is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No service request found")
    request_id = request.request_id

    existing = db.execute(
        select(Booking).where(
            Booking.request_id == request_id,
            Booking.booking_status.notin_((BookingStatus.CANCELLED, BookingStatus.COMPLETED)),
        )
    ).scalars().first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking already exists")

    provider = db.get(Provider, provider_id)
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")

    def _unavailable_error() -> None:
        db.rollback()
        fresh_request = db.execute(
            select(ServiceRequest).where(ServiceRequest.complaint_id == complaint_id)
        ).scalars().first()
        providers = _ranked_provider_payloads(db, fresh_request) if fresh_request else []
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "PROVIDER_NO_LONGER_AVAILABLE",
                "message": "Provider no longer available. Please choose another provider from the refreshed list.",
                "providers": providers,
            },
        )

    # Atomic UPDATE ... WHERE status='AVAILABLE' prevents double-booking.
    # If the provider was claimed by a lower-priority complaint, preempt that pending
    # booking so the higher-priority complaint wins.
    for attempt in (0, 1):
        provider = db.get(Provider, provider_id)
        if provider is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")

        if provider.availability_status == ProviderAvailability.AVAILABLE:
            claim = db.execute(
                update(Provider)
                .where(
                    Provider.provider_id == provider_id,
                    Provider.availability_status == ProviderAvailability.AVAILABLE,
                    Provider.verification_status == ProviderVerification.VERIFIED,
                )
                .values(availability_status=ProviderAvailability.BUSY)
            )
            if claim.rowcount == 1:
                provider.availability_status = ProviderAvailability.BUSY
                break
            # Someone else won the race; drop stale state before deciding.
            db.rollback()

        if attempt == 0:
            pending = db.execute(
                select(Booking)
                .where(
                    Booking.provider_id == provider_id,
                    Booking.booking_status == BookingStatus.BOOKING_PENDING,
                )
                .order_by(Booking.requested_at.asc())
            ).scalars().first()
            if pending is not None:
                current = db.get(Complaint, complaint_id)
                other = pending.service_request.complaint
                if _priority_rank_value(current.priority) < _priority_rank_value(other.priority):
                    pending.booking_status = BookingStatus.CANCELLED
                    pending.cancelled_at = _now()
                    pending.provider.availability_status = ProviderAvailability.AVAILABLE
                    _mark_assignment(db, pending.request_id, provider_id, AssignmentStatus.REJECTED)
                    _requeue_complaint(
                        db,
                        pending,
                        pending.service_request,
                        "Preempted by a higher-priority complaint",
                    )
                    # Do not globally requeue waiting complaints here: this provider is
                    # immediately claimed by the higher-priority booking below.
                    _notify_customer(
                        db,
                        pending,
                        "Booking preempted",
                        "Your booking was preempted by a higher-priority complaint. We are finding another provider.",
                        NotificationType.BOOKING,
                    )
                    db.flush()
                    continue

        _unavailable_error()

    request = db.get(ServiceRequest, request_id)
    complaint = db.get(Complaint, complaint_id)
    if request is None or complaint is None:
        _unavailable_error()

    booking = Booking(
        request_id=request.request_id,
        customer_id=customer_id,
        provider_id=provider.provider_id,
        booking_status=BookingStatus.BOOKING_PENDING,
    )
    db.add(booking)
    db.flush()

    request.status = ServiceRequestStatus.ASSIGNED
    _mark_assignment(db, request.request_id, provider.provider_id, AssignmentStatus.SELECTED)
    _move_complaint(db, booking, ComplaintStatus.BOOKING_PENDING, "Provider selected; booking requested")
    _notify_provider(
        db,
        booking,
        "New booking request",
        f"A customer booked you for complaint {complaint.reference_no or complaint.complaint_id}.",
        NotificationType.BOOKING,
    )

    db.commit()
    db.refresh(booking)
    return booking


def cancel_booking(db: Session, customer: Customer, booking_id: int) -> Booking:
    booking = _load_booking(db, booking_id)
    if booking.customer_id != customer.customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.booking_status not in (
        BookingStatus.BOOKING_PENDING,
        BookingStatus.BOOKING_ACCEPTED,
        BookingStatus.PROVIDER_ON_THE_WAY,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Booking can only be cancelled before work starts",
        )

    request = booking.service_request
    booking.booking_status = BookingStatus.CANCELLED
    booking.cancelled_at = _now()
    became_available = booking.provider.availability_status != ProviderAvailability.AVAILABLE
    booking.provider.availability_status = ProviderAvailability.AVAILABLE
    if became_available:
        from app.services.matching_service import requeue_waiting_for_service
        requeue_waiting_for_service(db, booking.provider.service_type)
    _mark_assignment(db, request.request_id, booking.provider_id, AssignmentStatus.REJECTED)

    target = _requeue_complaint(db, booking, request, "Customer cancelled the booking")
    _notify_provider(
        db,
        booking,
        "Booking cancelled",
        f"The customer cancelled booking #{booking.booking_id}.",
        NotificationType.BOOKING,
    )

    db.commit()
    db.refresh(booking)
    booking.requeued_to = target.value  # transient hint for the API response
    return booking


# --- Provider actions --------------------------------------------------------

def accept_booking(db: Session, user, booking_id: int) -> Booking:
    provider = provider_service.get_provider_for_user(db, user)
    booking = _load_booking(db, booking_id)
    if booking.provider_id != provider.provider_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.booking_status != BookingStatus.BOOKING_PENDING:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking is not pending")

    booking.booking_status = BookingStatus.BOOKING_ACCEPTED
    booking.accepted_at = _now()
    _move_complaint(db, booking, ComplaintStatus.BOOKING_ACCEPTED, "Provider accepted the booking")

    # Spec §7: OTP is generated once, at booking acceptance.
    otp_service.create_for_booking(db, booking)

    _notify_customer(
        db,
        booking,
        "Booking accepted",
        f"{provider.name} accepted your booking. A completion OTP is now available.",
        NotificationType.BOOKING,
    )
    db.commit()
    db.refresh(booking)
    return booking


def reject_booking(db: Session, user, booking_id: int) -> Booking:
    provider = provider_service.get_provider_for_user(db, user)
    booking = _load_booking(db, booking_id)
    if booking.provider_id != provider.provider_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.booking_status != BookingStatus.BOOKING_PENDING:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking is not pending")

    request = booking.service_request
    booking.booking_status = BookingStatus.CANCELLED
    booking.cancelled_at = _now()
    became_available = booking.provider.availability_status != ProviderAvailability.AVAILABLE
    booking.provider.availability_status = ProviderAvailability.AVAILABLE
    if became_available:
        from app.services.matching_service import requeue_waiting_for_service
        requeue_waiting_for_service(db, booking.provider.service_type)
    _mark_assignment(db, request.request_id, booking.provider_id, AssignmentStatus.REJECTED)

    target = _requeue_complaint(db, booking, request, "Provider rejected the booking")
    _notify_customer(
        db,
        booking,
        "Provider unavailable",
        "The provider declined your booking. We are finding another provider.",
        NotificationType.BOOKING,
    )
    db.commit()
    db.refresh(booking)
    booking.requeued_to = target.value
    return booking


def mark_on_the_way(db: Session, user, booking_id: int) -> Booking:
    provider = provider_service.get_provider_for_user(db, user)
    booking = _load_booking(db, booking_id)
    if booking.provider_id != provider.provider_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.booking_status != BookingStatus.BOOKING_ACCEPTED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking is not accepted")

    booking.booking_status = BookingStatus.PROVIDER_ON_THE_WAY
    _move_complaint(db, booking, ComplaintStatus.PROVIDER_ON_THE_WAY, "Provider is on the way")
    _notify_customer(
        db, booking, "Provider on the way", f"{provider.name} is on the way.", NotificationType.BOOKING
    )
    db.commit()
    db.refresh(booking)
    return booking


def start_work(db: Session, user, booking_id: int) -> Booking:
    provider = provider_service.get_provider_for_user(db, user)
    booking = _load_booking(db, booking_id)
    if booking.provider_id != provider.provider_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.booking_status != BookingStatus.PROVIDER_ON_THE_WAY:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Provider is not on the way")

    booking.booking_status = BookingStatus.WORK_IN_PROGRESS
    booking.started_at = _now()
    _move_complaint(db, booking, ComplaintStatus.WORK_IN_PROGRESS, "Work started")
    _notify_customer(
        db, booking, "Work started", f"{provider.name} started working on your complaint.", NotificationType.BOOKING
    )
    db.commit()
    db.refresh(booking)
    return booking


def work_done(db: Session, user, booking_id: int) -> Booking:
    provider = provider_service.get_provider_for_user(db, user)
    booking = _load_booking(db, booking_id)
    if booking.provider_id != provider.provider_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.booking_status != BookingStatus.WORK_IN_PROGRESS:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Work is not in progress")

    booking.booking_status = BookingStatus.WAITING_FOR_OTP
    _move_complaint(db, booking, ComplaintStatus.WAITING_FOR_OTP, "Work completed; waiting for OTP")

    # Keep the OTP usable even if the job took longer than the original window.
    otp_service.refresh_expiry_if_expired(db, booking.booking_id)

    _notify_customer(
        db,
        booking,
        "Work completed — share OTP",
        "The provider marked the work as done. Share your 6-digit OTP to verify completion.",
        NotificationType.OTP,
    )
    db.commit()
    db.refresh(booking)
    return booking


# --- Tracking / history ------------------------------------------------------

def get_active_booking(db: Session, user) -> tuple[Booking | None, str]:
    """Return the caller's ongoing booking plus which side they are on."""
    if user.role.value == "customer":
        customer = user.customer
        if customer is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer profile missing")
        complaint = db.execute(
            select(Complaint)
            .where(Complaint.customer_id == customer.customer_id, Complaint.status != ComplaintStatus.COMPLETED)
            .order_by(Complaint.created_at.desc())
        ).scalars().first()
        if complaint is None:
            return None, "customer"
        request = db.execute(
            select(ServiceRequest).where(ServiceRequest.complaint_id == complaint.complaint_id)
        ).scalars().first()
        if request is None:
            return None, "customer"
        booking = db.execute(
            select(Booking)
            .where(
                Booking.request_id == request.request_id,
                Booking.booking_status.in_(ACTIVE_BOOKING_STATUSES),
            )
            .order_by(Booking.requested_at.desc())
        ).scalars().first()
        return booking, "customer"

    provider = provider_service.get_provider_for_user(db, user)
    booking = db.execute(
        select(Booking)
        .where(
            Booking.provider_id == provider.provider_id,
            Booking.booking_status.in_(ACTIVE_BOOKING_STATUSES),
        )
        .order_by(Booking.requested_at.desc())
    ).scalars().first()
    return booking, "provider"


_PRIORITY_RANK = {"High": 0, "Medium": 1, "Low": 2}


def _booking_priority_rank(booking: Booking) -> int:
    try:
        priority = booking.service_request.complaint.priority
    except Exception:
        priority = None
    return _PRIORITY_RANK.get(priority, 3)


def get_booking_history(db: Session, user) -> list[Booking]:
    stmt = select(Booking).options(
        joinedload(Booking.service_request).joinedload(ServiceRequest.complaint),
        joinedload(Booking.customer).joinedload(Customer.user),
        joinedload(Booking.provider),
    )
    if user.role.value == "customer":
        customer = user.customer
        if customer is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer profile missing")
        stmt = stmt.where(Booking.customer_id == customer.customer_id).order_by(Booking.requested_at.desc())
        return list(db.execute(stmt).unique().scalars().all())

    provider = provider_service.get_provider_for_user(db, user)
    stmt = stmt.where(Booking.provider_id == provider.provider_id)
    bookings = list(db.execute(stmt).unique().scalars().all())
    bookings.sort(key=lambda b: (_booking_priority_rank(b), b.requested_at))
    return bookings


def get_booking(db: Session, user, booking_id: int) -> Booking:
    booking = _load_booking(db, booking_id)
    if user.role.value == "customer":
        if user.customer is None or booking.customer_id != user.customer.customer_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    else:
        provider = provider_service.get_provider_for_user(db, user)
        if booking.provider_id != provider.provider_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    return booking


def booking_payload(booking: Booking) -> dict:
    """Flat representation shared by every booking endpoint."""
    complaint = booking.service_request.complaint
    return {
        "booking_id": booking.booking_id,
        "request_id": booking.request_id,
        "complaint_id": complaint.complaint_id,
        "reference_no": complaint.reference_no,
        "complaint_status": complaint.status.value,
        "customer_id": booking.customer_id,
        "customer_name": booking.customer.user.name if booking.customer.user else None,
        "provider_id": booking.provider_id,
        "provider_name": booking.provider.name,
        "provider_phone": booking.provider.phone,
        "service_type": booking.service_request.service_type,
        "priority": complaint.priority,
        "location": complaint.location,
        "latitude": complaint.latitude,
        "longitude": complaint.longitude,
        "booking_status": booking.booking_status.value,
        "requested_at": booking.requested_at,
        "accepted_at": booking.accepted_at,
        "started_at": booking.started_at,
        "completed_at": booking.completed_at,
        "cancelled_at": booking.cancelled_at,
        "requeued_to": getattr(booking, "requeued_to", None),
    }
