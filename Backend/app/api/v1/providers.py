"""Provider matching + provider self-service endpoints."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_customer, require_provider
from app.models import ProviderAvailability, User
from app.schemas.provider import (
    BookingCreate,
    BookingResponse,
    MyProviderProfile,
    ProviderAvailabilityUpdate,
    ProviderCard,
    ProviderProfile,
    RankedProvidersResponse,
)
from app.services import booking_service, provider_service

router = APIRouter(prefix="/providers", tags=["Providers"])


def _customer(user: User):
    if user.customer is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail="Customer profile missing")
    return user.customer


def _me(provider) -> MyProviderProfile:
    return MyProviderProfile(
        provider_id=provider.provider_id,
        user_id=provider.user_id,
        external_id=provider.external_id,
        name=provider.name,
        phone=provider.phone,
        service_type=provider.service_type,
        skills=provider.skills,
        experience_years=provider.experience_years,
        hourly_rate=provider.hourly_rate,
        rating_average=provider.rating_average,
        completed_jobs=provider.completed_jobs,
        availability_status=provider.availability_status.value,
        service_area=provider.service_area,
        verification_status=provider.verification_status.value,
    )


@router.get("/ranked", response_model=RankedProvidersResponse)
def ranked_providers(
    complaint_id: int,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
) -> RankedProvidersResponse:
    complaint, _req, ranked, service_type = booking_service.get_providers_for_complaint(
        db, _customer(user), complaint_id
    )
    items = [
        ProviderCard(
            provider_id=item["provider"].provider_id,
            name=item["provider"].name,
            service_type=item["provider"].service_type,
            skills=item["provider"].skills,
            experience_years=item["provider"].experience_years,
            hourly_rate=item["provider"].hourly_rate,
            rating_average=item["provider"].rating_average,
            completed_jobs=item["provider"].completed_jobs,
            availability_status=item["provider"].availability_status.value,
            service_area=item["provider"].service_area,
            distance_km=item["distance_km"],
            match_score=item["match_score"],
        )
        for item in ranked
    ]
    return RankedProvidersResponse(
        complaint_id=complaint.complaint_id, service_type=service_type, providers=items
    )


# --- Provider self-service (declared before /{provider_id}) -------------------

@router.get("/me", response_model=MyProviderProfile)
def my_profile(
    user: User = Depends(require_provider),
    db: Session = Depends(get_db),
) -> MyProviderProfile:
    return _me(provider_service.get_provider_for_user(db, user))


@router.patch("/me/availability", response_model=MyProviderProfile)
def update_availability(
    payload: ProviderAvailabilityUpdate,
    user: User = Depends(require_provider),
    db: Session = Depends(get_db),
) -> MyProviderProfile:
    provider = provider_service.set_availability(
        db, user, ProviderAvailability(payload.availability_status)
    )
    return _me(provider)


# --- Customer booking helper (kept for backward compatibility) ---------------

@router.post("/book", response_model=BookingResponse)
def book(
    payload: BookingCreate,
    complaint_id: int,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    booking = booking_service.book_provider(db, _customer(user), complaint_id, payload.provider_id)
    return BookingResponse(
        booking_id=booking.booking_id,
        request_id=booking.request_id,
        provider_id=booking.provider_id,
        booking_status=booking.booking_status.value,
        requested_at=booking.requested_at,
        accepted_at=booking.accepted_at,
    )


@router.get("/{provider_id}", response_model=ProviderProfile)
def provider_profile(
    provider_id: int,
    _user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    provider = booking_service.get_provider_detail(db, provider_id)
    return ProviderProfile(
        provider_id=provider.provider_id,
        name=provider.name,
        service_type=provider.service_type,
        skills=provider.skills,
        experience_years=provider.experience_years,
        hourly_rate=provider.hourly_rate,
        rating_average=provider.rating_average,
        completed_jobs=provider.completed_jobs,
        availability_status=provider.availability_status.value,
        service_area=provider.service_area,
        distance_km=0.0,
        match_score=0.0,
        phone=provider.phone,
        verification_status=provider.verification_status.value,
    )
