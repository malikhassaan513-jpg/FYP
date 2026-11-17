"""Metadata endpoints (authenticated API, public data)."""
from fastapi import APIRouter

from app.core.constants import ATTOCK_ZONES
from app.schemas.meta import ZonesResponse

router = APIRouter(prefix="/meta", tags=["Metadata"])


@router.get("/zones", response_model=ZonesResponse)
def zones() -> ZonesResponse:
    """The fixed Attock zone list used by complaint location validation."""
    return ZonesResponse(zones=list(ATTOCK_ZONES))
