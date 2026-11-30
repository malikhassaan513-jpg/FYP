"""Admin request/response schemas."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class DashboardResponse(BaseModel):
    total_customers: int
    total_providers: int
    total_complaints: int
    open_complaints: int
    active_bookings: int
    waiting_requests: int
    providers_by_availability: dict[str, int]
    providers_by_verification: dict[str, int]
    providers_by_service_type: dict[str, int]
    complaints_by_status: dict[str, int]


class AdminComplaintItem(BaseModel):
    complaint_id: int
    reference_no: str | None = None
    customer_name: str | None = None
    category: str | None = None
    sub_issue: str | None = None
    priority: str | None = None
    status: str
    location: str | None = None
    created_at: datetime
    overdue: bool = False


class AdminComplaintList(BaseModel):
    total: int
    items: list[AdminComplaintItem]


class AdminProviderItem(BaseModel):
    provider_id: int
    name: str
    phone: str | None = None
    service_type: str
    experience_years: int
    rating_average: float
    completed_jobs: int
    availability_status: str
    verification_status: str
    service_area: str | None = None


class AdminProviderList(BaseModel):
    total: int
    items: list[AdminProviderItem]


class AdminProviderUpdate(BaseModel):
    verification_status: Literal["pending", "verified", "rejected"] | None = None
    availability_status: Literal["available", "busy", "offline"] | None = None


class AdminUserItem(BaseModel):
    user_id: int
    name: str
    email: str | None = None
    phone: str | None = None
    role: str
    status: str
    created_at: datetime


class AdminUserList(BaseModel):
    total: int
    items: list[AdminUserItem]


class AdminUserStatusUpdate(BaseModel):
    status: Literal["active", "inactive", "suspended"]


class DailyCount(BaseModel):
    date: str
    count: int


class ServiceAnalytics(BaseModel):
    complaints_last_14_days: list[DailyCount]
    complaints_by_priority: dict[str, int]
    complaints_by_category: dict[str, int]
    completed_bookings: int
    avg_completion_minutes: float | None = None
    ratings_count: int
    ratings_average: float | None = None
    ratings_distribution: dict[str, int]
