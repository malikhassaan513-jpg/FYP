"""Public metadata (fixed zone list for the location picker)."""
from pydantic import BaseModel


class ZonesResponse(BaseModel):
    zones: list[str]
