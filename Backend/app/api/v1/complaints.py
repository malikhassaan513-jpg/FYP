"""Complaint + AI endpoints (Module 2). Customer-only (spec §11)."""
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_customer
from app.models import User
from app.schemas.complaint import (
    ActiveComplaintResponse,
    AnalyzeRequest,
    AnalyzeResponse,
    ComplaintCreate,
    ComplaintDetailResponse,
    ComplaintResponse,
    LocationUpdate,
)
from app.services import complaint_service

router = APIRouter(prefix="/complaints", tags=["Complaints"])


def _customer(user: User):
    """Customer profile owned by the authenticated customer user."""
    if user.customer is None:
        raise RuntimeError("Customer profile missing for a customer-role user")
    return user.customer


@router.post("/analyze", response_model=AnalyzeResponse)
def analyze(payload: AnalyzeRequest, _user: User = Depends(require_customer)) -> AnalyzeResponse:
    """Classify an Urdu complaint without persisting anything (AI Analysis + AI Result screens)."""
    result = complaint_service.analyze_urdu_complaint(payload)
    return AnalyzeResponse(complaint_text_urdu=payload.complaint_text_urdu, **result)


@router.post("", response_model=ComplaintDetailResponse, status_code=status.HTTP_201_CREATED)
def create_complaint(
    payload: ComplaintCreate,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
) -> ComplaintDetailResponse:
    complaint = complaint_service.create_complaint(db, _customer(user), payload)
    return ComplaintDetailResponse.model_validate(complaint)


@router.get("", response_model=list[ComplaintResponse])
@router.get("/mine", response_model=list[ComplaintResponse])
def list_my_complaints(
    user: User = Depends(require_customer), db: Session = Depends(get_db)
) -> list[ComplaintResponse]:
    complaints = complaint_service.list_complaints(db, _customer(user))
    return [ComplaintResponse.model_validate(c) for c in complaints]


@router.get("/active", response_model=ActiveComplaintResponse)
def get_active(
    user: User = Depends(require_customer), db: Session = Depends(get_db)
) -> ActiveComplaintResponse:
    active = complaint_service.get_active_complaint(db, _customer(user).customer_id)
    return ActiveComplaintResponse(
        has_active=active is not None,
        complaint=ComplaintDetailResponse.model_validate(active) if active else None,
    )


@router.get("/{complaint_id}", response_model=ComplaintDetailResponse)
def get_complaint(
    complaint_id: int,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
) -> ComplaintDetailResponse:
    complaint = complaint_service.get_customer_complaint(db, _customer(user), complaint_id)
    return ComplaintDetailResponse.model_validate(complaint)


@router.patch("/{complaint_id}/location", response_model=ComplaintDetailResponse)
def set_location(
    complaint_id: int,
    payload: LocationUpdate,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
) -> ComplaintDetailResponse:
    complaint = complaint_service.set_location(db, _customer(user), complaint_id, payload)
    return ComplaintDetailResponse.model_validate(complaint)
