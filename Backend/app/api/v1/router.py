"""Aggregates all v1 routers."""
from fastapi import APIRouter

from app.api.v1 import (
    admin,
    auth,
    bookings,
    complaints,
    internal,
    meta,
    notifications,
    otp,
    providers,
    ratings,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(meta.router)
api_router.include_router(complaints.router)
api_router.include_router(providers.router)
api_router.include_router(bookings.router)
api_router.include_router(otp.router)
api_router.include_router(ratings.router)
api_router.include_router(notifications.router)
api_router.include_router(admin.router)
api_router.include_router(internal.router)
