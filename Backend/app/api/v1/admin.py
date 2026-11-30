"""Admin endpoints (spec §4.8) — dashboard, management, analytics, reports."""
import csv
import io

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_admin
from app.models import ProviderAvailability, ProviderVerification, User, UserRole, UserStatus, ComplaintStatus
from app.schemas.admin import (
    AdminComplaintItem,
    AdminComplaintList,
    AdminProviderItem,
    AdminProviderList,
    AdminProviderUpdate,
    AdminUserItem,
    AdminUserList,
    AdminUserStatusUpdate,
    DashboardResponse,
    ServiceAnalytics,
)
from app.services import admin_service, metrics_service

router = APIRouter(prefix="/admin", tags=["Admin"], dependencies=[Depends(require_admin)])


# --- Dashboard ---------------------------------------------------------------

@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(db: Session = Depends(get_db)) -> DashboardResponse:
    return DashboardResponse(**admin_service.dashboard(db))


# --- Complaints --------------------------------------------------------------

@router.get("/complaints", response_model=AdminComplaintList)
def complaints(
    status_filter: ComplaintStatus | None = Query(default=None, alias="status"),
    category: str | None = None,
    priority: str | None = Query(default=None),
    overdue: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> AdminComplaintList:
    total, rows = admin_service.list_complaints(
        db,
        status_filter=status_filter,
        category=category,
        priority=priority,
        overdue=overdue,
        limit=limit,
        offset=offset,
    )
    return AdminComplaintList(total=total, items=[AdminComplaintItem(**row) for row in rows])


# --- Providers ---------------------------------------------------------------

def _provider_item(provider) -> AdminProviderItem:
    return AdminProviderItem(
        provider_id=provider.provider_id,
        name=provider.name,
        phone=provider.phone,
        service_type=provider.service_type,
        experience_years=provider.experience_years,
        rating_average=provider.rating_average,
        completed_jobs=provider.completed_jobs,
        availability_status=provider.availability_status.value,
        verification_status=provider.verification_status.value,
        service_area=provider.service_area,
    )


@router.get("/providers", response_model=AdminProviderList)
def providers(
    verification: ProviderVerification | None = None,
    availability: ProviderAvailability | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> AdminProviderList:
    total, rows = admin_service.list_providers(
        db, verification=verification, availability=availability, limit=limit, offset=offset
    )
    return AdminProviderList(total=total, items=[_provider_item(p) for p in rows])


@router.patch("/providers/{provider_id}", response_model=AdminProviderItem)
def update_provider(
    provider_id: int,
    payload: AdminProviderUpdate,
    db: Session = Depends(get_db),
) -> AdminProviderItem:
    provider = admin_service.update_provider(
        db,
        provider_id,
        verification=ProviderVerification(payload.verification_status) if payload.verification_status else None,
        availability=ProviderAvailability(payload.availability_status) if payload.availability_status else None,
    )
    return _provider_item(provider)


# --- Users -------------------------------------------------------------------

@router.get("/users", response_model=AdminUserList)
def users(
    role: UserRole | None = None,
    status_filter: UserStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> AdminUserList:
    total, rows = admin_service.list_users(
        db, role=role, status_filter=status_filter, limit=limit, offset=offset
    )
    return AdminUserList(
        total=total,
        items=[
            AdminUserItem(
                user_id=u.user_id,
                name=u.name,
                email=u.email,
                phone=u.phone,
                role=u.role.value,
                status=u.status.value,
                created_at=u.created_at,
            )
            for u in rows
        ],
    )


@router.patch("/users/{user_id}/status", response_model=AdminUserItem)
def update_user_status(
    user_id: int,
    payload: AdminUserStatusUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminUserItem:
    user = admin_service.set_user_status(db, admin, user_id, UserStatus(payload.status))
    return AdminUserItem(
        user_id=user.user_id,
        name=user.name,
        email=user.email,
        phone=user.phone,
        role=user.role.value,
        status=user.status.value,
        created_at=user.created_at,
    )


# --- Analytics ---------------------------------------------------------------

@router.get("/analytics/ml")
def analytics_ml() -> dict:
    return metrics_service.ml_metrics()


@router.get("/analytics/service", response_model=ServiceAnalytics)
def analytics_service(db: Session = Depends(get_db)) -> ServiceAnalytics:
    return ServiceAnalytics(**admin_service.service_analytics(db))


@router.get("/reports")
def reports(db: Session = Depends(get_db)) -> Response:
    rows = admin_service.complaint_report_rows(db)
    buffer = io.StringIO()
    fieldnames = [
        "reference_no",
        "customer",
        "category",
        "sub_issue",
        "priority",
        "status",
        "location",
        "created_at",
    ]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="complaints_report.csv"'},
    )
