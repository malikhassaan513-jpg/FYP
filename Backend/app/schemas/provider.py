"""Provider matching + booking schemas."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class ProviderCard(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider_id: int
    name: str
    service_type: str
    skills: str | None = None
    experience_years: int
    hourly_rate: float
    rating_average: float
    completed_jobs: int
    availability_status: str
    service_area: str | None = None
    distance_km: float
    match_score: float


class ProviderProfile(ProviderCard):
    phone: str | None = None
    verification_status: str


class ProviderAvailabilityUpdate(BaseModel):
    availability_status: Literal["available", "busy", "offline"]


class MyProviderProfile(BaseModel):
    provider_id: int
    user_id: int | None = None
    external_id: str | None = None
    name: str
    phone: str | None = None
    service_type: str
    skills: str | None = None
    experience_years: int
    hourly_rate: float
    rating_average: float
    completed_jobs: int
    availability_status: str
    service_area: str | None = None
    verification_status: str


class RankedProvidersResponse(BaseModel):
    complaint_id: int
    service_type: str
    providers: list[ProviderCard]


class BookingCreate(BaseModel):
    provider_id: int


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    booking_id: int
    request_id: int
    provider_id: int
    booking_status: str
    requested_at: datetime
    accepted_at: datetime | None = None


class BookingDetail(BookingResponse):
    provider_name: str | None = None
    service_type: str | None = None
