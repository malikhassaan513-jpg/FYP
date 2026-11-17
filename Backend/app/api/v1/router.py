"""Aggregates all v1 routers."""
from fastapi import APIRouter

from app.api.v1 import (
    auth,
    bookings,
    complaints,
    meta,
    notifications,
    otp,
    providers,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(meta.router)
api_router.include_router(complaints.router)
api_router.include_router(providers.router)
api_router.include_router(bookings.router)
api_router.include_router(otp.router)
api_router.include_router(notifications.router)
