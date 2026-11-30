"""Complaint business logic: AI analysis, creation, querying, location.

Implements the most important business rule (spec §11):
each customer may have only ONE active complaint at a time.
"""
from datetime import datetime, timezone
from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.state_machine import validate_transition
from app.models import AIAnalysis, Complaint, ComplaintStatus, ComplaintStatusHistory, Customer
from app.schemas.complaint import AnalyzeRequest, ComplaintCreate, LocationUpdate
from app.services.ml_service import get_ml_service

# Active statuses = every status except the terminal COMPLETED (spec §11, §14).
ACTIVE_STATUSES: tuple[ComplaintStatus, ...] = tuple(
    s for s in ComplaintStatus if s != ComplaintStatus.COMPLETED
)

ACTIVE_COMPLAINT_MESSAGE = "آپ کی پہلے سے ایک فعال شکایت موجود ہے۔"


# --- Helpers -----------------------------------------------------------------

def _next_reference_no(db: Session) -> str:
    """Human-readable reference, e.g. C-2026-00042 (per-year sequence).

    Uses a database sequence when available (PostgreSQL), with a portable fallback.
    """
    year = datetime.now(timezone.utc).year
    bind = db.get_bind()
    dialect = bind.dialect.name if bind is not None else ""
    seq_val = None
    if dialect == "postgresql":
        try:
            seq_val = db.execute(text("SELECT nextval('complaint_reference_seq')")).scalar_one()
        except Exception:
            seq_val = None
    if seq_val is None:
        # Portable fallback: use a dedicated counter row in complaint_reference_counters.
        # This avoids count()+1 race/duplication issues.
        try:
            if dialect == "sqlite":
                db.execute(
                    text(
                        "INSERT INTO complaint_reference_counters(year, value) VALUES (:year, 1) "
                        "ON CONFLICT(year) DO UPDATE SET value = value + 1"
                    ),
                    {"year": year},
                )
                seq_val = db.execute(
                    text("SELECT value FROM complaint_reference_counters WHERE year = :year"),
                    {"year": year},
                ).scalar_one()
            else:
                # Generic: try sequence-named table fallback, else max on numeric suffix is unsafe;
                # use a simple locked counter table.
                db.execute(
                    text(
                        "INSERT INTO complaint_reference_counters(year, value) VALUES (:year, 1) "
                        "ON CONFLICT(year) DO UPDATE SET value = value + 1"
                    ),
                    {"year": year},
                )
                seq_val = db.execute(
                    text("SELECT value FROM complaint_reference_counters WHERE year = :year"),
                    {"year": year},
                ).scalar_one()
        except Exception:
            # Self-healing fallback for dev/test DBs before migration.
            try:
                db.execute(text("CREATE TABLE IF NOT EXISTS complaint_reference_counters (year INTEGER PRIMARY KEY, value INTEGER NOT NULL)"))
                db.execute(
                    text(
                        "INSERT INTO complaint_reference_counters(year, value) VALUES (:year, 1) "
                        "ON CONFLICT(year) DO UPDATE SET value = value + 1"
                    ),
                    {"year": year},
                )
                seq_val = db.execute(
                    text("SELECT value FROM complaint_reference_counters WHERE year = :year"),
                    {"year": year},
                ).scalar_one()
            except Exception:
                max_ref = db.execute(
                    select(func.max(Complaint.reference_no)).where(Complaint.reference_no.like(f"C-{year}-%"))
                ).scalar_one()
                if max_ref:
                    try:
                        seq_val = int(str(max_ref).split("-")[-1]) + 1
                    except Exception:
                        seq_val = 1
                else:
                    seq_val = 1
    return f"C-{year}-{int(seq_val):05d}"


def _record_status(db: Session, complaint: Complaint, note: str | None = None) -> None:
    """Append to the complaint's status-history audit trail."""
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.complaint_id,
            status=complaint.status.value,
            note=note,
        )
    )


# --- AI analysis -------------------------------------------------------------

def analyze_urdu_complaint(payload: AnalyzeRequest) -> dict:
    """AI layer: Urdu text -> category, sub-issue, priority, department (spec §3)."""
    service = get_ml_service()
    result = service.classify(payload.complaint_text_urdu)
    result["model_version"] = service.analysis_meta()["model_version"]
    return result


# --- Active-complaint guard --------------------------------------------------

def get_active_complaint(db: Session, customer_id: int) -> Complaint | None:
    stmt = (
        select(Complaint)
        .where(
            Complaint.customer_id == customer_id,
            Complaint.status.in_(ACTIVE_STATUSES),
        )
        .order_by(Complaint.created_at.desc())
        .options(joinedload(Complaint.ai_analysis))
    )
    return db.execute(stmt).scalars().first()


def ensure_no_active_complaint(db: Session, customer_id: int) -> None:
    active = get_active_complaint(db, customer_id)
    if active is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "ACTIVE_COMPLAINT_EXISTS",
                "message": ACTIVE_COMPLAINT_MESSAGE,
                "action": "view_active_complaint",
                "active_complaint_id": active.complaint_id,
            },
        )


# --- CRUD --------------------------------------------------------------------

def create_complaint(db: Session, customer: Customer, payload: ComplaintCreate) -> Complaint:
    ensure_no_active_complaint(db, customer.customer_id)

    complaint = Complaint(
        customer_id=customer.customer_id,
        complaint_text_urdu=payload.complaint_text_urdu,
        category=payload.category,
        sub_issue=payload.sub_issue,
        priority=payload.priority,
        # Classified, awaiting location (spec §13: Confirm Complaint -> Location)
        status=ComplaintStatus.LOCATION_REQUIRED,
    )
    db.add(complaint)
    db.flush()
    complaint.reference_no = _next_reference_no(db)
    _record_status(db, complaint, note="Complaint submitted and classified")

    analysis = get_ml_service().classify(payload.complaint_text_urdu)
    db.add(
        AIAnalysis(
            complaint_id=complaint.complaint_id,
            category=payload.category,           # confirmed value (may have been edited)
            sub_issue=payload.sub_issue,
            priority=payload.priority,
            confidence=analysis["confidence"],  # stored for ML analytics only
            model_version=get_ml_service().analysis_meta()["model_version"],
        )
    )
    db.commit()
    db.refresh(complaint)
    return complaint


def list_complaints(db: Session, customer: Customer) -> list[Complaint]:
    stmt = (
        select(Complaint)
        .where(Complaint.customer_id == customer.customer_id)
        .order_by(Complaint.created_at.desc())
        .options(joinedload(Complaint.ai_analysis))
    )
    return list(db.execute(stmt).scalars().all())


def _load_for_customer(db: Session, customer: Customer, complaint_id: int) -> Complaint:
    complaint = db.get(
        Complaint,
        complaint_id,
        options=[selectinload(Complaint.ai_analysis), selectinload(Complaint.status_history)],
    )
    # 404 (not 403) for other customers' complaints — avoids leaking existence.
    if complaint is None or complaint.customer_id != customer.customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found")
    return complaint


def get_customer_complaint(db: Session, customer: Customer, complaint_id: int) -> Complaint:
    return _load_for_customer(db, customer, complaint_id)


def set_location(db: Session, customer: Customer, complaint_id: int, payload: LocationUpdate) -> Complaint:
    complaint = _load_for_customer(db, customer, complaint_id)
    if complaint.status != ComplaintStatus.LOCATION_REQUIRED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Location not expected in status {complaint.status.value}",
        )

    validate_transition(complaint.status, ComplaintStatus.FINDING_PROVIDER)
    complaint.latitude = payload.latitude
    complaint.longitude = payload.longitude
    complaint.location = payload.area
    complaint.status = ComplaintStatus.FINDING_PROVIDER
    _record_status(db, complaint, note="Location confirmed; finding providers")
    db.commit()
    db.refresh(complaint)
    return complaint
