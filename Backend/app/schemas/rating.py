"""Two-way rating schemas (spec §4.6)."""
from datetime import datetime

from pydantic import BaseModel, Field


class RatingCreate(BaseModel):
    booking_id: int
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=500)


class RatingResponse(BaseModel):
    rating_id: int
    booking_id: int
    from_user_id: int
    from_role: str
    to_user_id: int | None = None
    rating: int
    comment: str | None = None
    created_at: datetime


class ProviderRatingItem(BaseModel):
    rating_id: int
    rating: int
    comment: str | None = None
    customer_name: str | None = None
    created_at: datetime


class ProviderRatingSummary(BaseModel):
    provider_id: int
    rating_average: float
    rating_count: int
    ratings: list[ProviderRatingItem]
