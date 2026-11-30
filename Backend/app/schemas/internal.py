"""Internal/debug schemas — admin-only, never part of the public contract."""
from pydantic import Field

from app.schemas.complaint import AnalyzeResponse


class PredictTestResponse(AnalyzeResponse):
    """Raw model output for diagnostics. Unlike /analyze, confidence is exposed."""

    confidence: float = Field(ge=0.0, le=1.0)
