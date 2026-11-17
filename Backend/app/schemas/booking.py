"""Booking lifecycle request/response schemas."""
from datetime import datetime

from pydantic import BaseModel


class BookingCreateRequest(BaseModel):
    complaint_id: int
    provider_id: int


class BookingOut(BaseModel):
    booking_id: int
    request_id: int
    complaint_id: int
    reference_no: str | None = None
    complaint_status: str
    customer_id: int
    customer_name: str | None = None
    provider_id: int
    provider_name: str
    provider_phone: str | None = None
    service_type: str
    priority: str | None = None
    location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    booking_status: str
    requested_at: datetime
    accepted_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    # Populated after reject/cancel so the app knows the complaint was re-queued.
    requeued_to: str | None = None


class BookingActionResponse(BookingOut):
    message: str


class ActiveBookingResponse(BaseModel):
    has_active_booking: bool
    role: str
    booking: BookingOut | None = None
