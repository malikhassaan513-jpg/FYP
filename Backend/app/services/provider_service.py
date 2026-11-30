"""Provider self-service lookups (spec §4.3)."""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Provider, ProviderAvailability, User


def get_provider_for_user(db: Session, user: User) -> Provider:
    """Resolve the Provider row linked to the authenticated provider account."""
    provider = db.execute(select(Provider).where(Provider.user_id == user.user_id)).scalars().first()
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "PROVIDER_PROFILE_MISSING",
                "message": "No provider profile is linked to this account. Contact the administrator.",
            },
        )
    return provider


def set_availability(db: Session, user: User, availability: ProviderAvailability) -> Provider:
    provider = get_provider_for_user(db, user)
    became_available = (
        provider.availability_status != ProviderAvailability.AVAILABLE
        and availability == ProviderAvailability.AVAILABLE
    )
    provider.availability_status = availability
    if became_available:
        from app.services.matching_service import requeue_waiting_for_service
        requeue_waiting_for_service(db, provider.service_type)
    db.commit()
    db.refresh(provider)
    return provider
