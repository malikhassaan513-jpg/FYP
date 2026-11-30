"""Internal diagnostics — admin only."""
from fastapi import APIRouter, Depends

from app.core.deps import require_admin
from app.schemas.complaint import AnalyzeRequest
from app.schemas.internal import PredictTestResponse
from app.services import ml_service

router = APIRouter(
    prefix="/internal",
    tags=["Internal"],
    dependencies=[Depends(require_admin)],
)


@router.post("/predict-test", response_model=PredictTestResponse)
def predict_test(payload: AnalyzeRequest) -> PredictTestResponse:
    """Run raw classification without persisting anything (debug/research only).

    Returns the model's category, sub-issue, priority, department and raw
    confidence. The public /analyze endpoint deliberately hides confidence.
    """
    service = ml_service.get_ml_service()
    result = service.classify(payload.complaint_text_urdu)
    return PredictTestResponse(
        complaint_text_urdu=payload.complaint_text_urdu,
        model_version=service.analysis_meta()["model_version"],
        **result,
    )
