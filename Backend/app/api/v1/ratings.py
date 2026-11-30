"""Two-way rating endpoints (spec §4.6)."""
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models import User
from app.schemas.rating import ProviderRatingItem, ProviderRatingSummary, RatingCreate, RatingResponse
from app.services import rating_service

router = APIRouter(prefix="/ratings", tags=["Ratings"])


@router.post("", response_model=RatingResponse, status_code=status.HTTP_201_CREATED)
def create_rating(
    payload: RatingCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RatingResponse:
    rating = rating_service.create_rating(db, user, payload)
    return RatingResponse(
        rating_id=rating.rating_id,
        booking_id=rating.booking_id,
        from_user_id=rating.from_user_id,
        from_role=rating.from_role.value,
        to_user_id=rating.to_user_id,
        rating=rating.rating,
        comment=rating.comment,
        created_at=rating.created_at,
    )


@router.get("/provider/{provider_id}", response_model=ProviderRatingSummary)
def provider_ratings(
    provider_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProviderRatingSummary:
    provider, rows, average, count = rating_service.provider_rating_summary(db, provider_id)
    return ProviderRatingSummary(
        provider_id=provider.provider_id,
        rating_average=average,
        rating_count=count,
        ratings=[
            ProviderRatingItem(
                rating_id=r.rating_id,
                rating=r.rating,
                comment=r.comment,
                customer_name=r.from_user.name if r.from_user else None,
                created_at=r.created_at,
            )
            for r in rows
        ],
    )
