"""Complaint + AI-analysis request/response schemas."""
import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.core.constants import CATEGORY_TO_DEPARTMENT, normalize_attock_zone
from app.models.complaint import ComplaintStatus

Category = Literal["Electricity Issue", "Light Issue", "Plumbing Issue"]
Priority = Literal["High", "Medium", "Low"]

# Unicode ranges covering Urdu/Arabic script
_URDU_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_COMPLAINT_MIN, _COMPLAINT_MAX = 10, 1000


def validate_urdu_complaint_text(value: str) -> str:
    """Spec §4/§20: Urdu-script text only — no English/Roman Urdu, with sane length bounds."""
    text = value.strip()
    if len(text) < _COMPLAINT_MIN:
        raise ValueError(f"Complaint must be at least {_COMPLAINT_MIN} characters long")
    if len(text) > _COMPLAINT_MAX:
        raise ValueError(f"Complaint must be at most {_COMPLAINT_MAX} characters long")
    if _LATIN_RE.search(text):
        raise ValueError("Only Urdu script is allowed — English/Roman Urdu is not supported")
    if not _URDU_RE.search(text):
        raise ValueError("Complaint must be written in Urdu script")
    return text


# --- AI analysis -------------------------------------------------------------

class AnalyzeRequest(BaseModel):
    complaint_text_urdu: str

    @field_validator("complaint_text_urdu")
    @classmethod
    def _validate(cls, v: str) -> str:
        return validate_urdu_complaint_text(v)


class AnalyzeResponse(BaseModel):
    # extra="ignore": classify() also returns a raw confidence — deliberately dropped here.
    model_config = ConfigDict(extra="ignore")

    complaint_text_urdu: str
    category: Category
    sub_issue: str
    priority: Priority
    department: str
    model_version: str
    # NOTE: raw model confidence is deliberately not exposed (spec §20).


# --- Complaint CRUD ----------------------------------------------------------

class ComplaintCreate(BaseModel):
    """Persists a complaint after the customer confirms (or edits) the AI result."""

    complaint_text_urdu: str
    category: Category
    sub_issue: str = Field(min_length=3, max_length=80)
    priority: Priority

    @field_validator("complaint_text_urdu")
    @classmethod
    def _validate(cls, v: str) -> str:
        return validate_urdu_complaint_text(v)


class LocationUpdate(BaseModel):
    """Spec §10: coordinates are primary, area/zone is supporting information."""

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    area: str | None = Field(default=None, max_length=100)

    @field_validator("area")
    @classmethod
    def _validate_area(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        canonical = normalize_attock_zone(value)
        if canonical is None:
            raise ValueError(
                "Area must be one of the fixed Attock zones "
                "(see GET /api/v1/meta/zones)"
            )
        return canonical


class AIAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    analysis_id: int
    category: str
    sub_issue: str
    priority: str
    model_version: str
    analyzed_at: datetime


class StatusHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: ComplaintStatus
    note: str | None = None
    changed_at: datetime


class ComplaintResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    complaint_id: int
    reference_no: str | None = None
    complaint_text_urdu: str
    category: str | None = None
    sub_issue: str | None = None
    priority: str | None = None
    location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    status: ComplaintStatus
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def department(self) -> str | None:
        """Derived from category (spec §5) — never a separate ML prediction."""
        return CATEGORY_TO_DEPARTMENT.get(self.category) if self.category else None


class ComplaintDetailResponse(ComplaintResponse):
    ai_analysis: AIAnalysisResponse | None = None
    status_history: list[StatusHistoryResponse] = Field(default_factory=list)


class ActiveComplaintResponse(BaseModel):
    """Backs the 'View Active Complaint' UI (spec §11)."""

    has_active: bool
    complaint: ComplaintDetailResponse | None = None
