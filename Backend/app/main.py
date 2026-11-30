"""FastAPI application entrypoint.

Run (from the Backend/ folder):
    uvicorn app.main:app --reload
"""
import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.models  # noqa: F401 - registers all ORM models on Base.metadata
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.services import maintenance_service
from app.services.ml_service import get_ml_service

logger = logging.getLogger("fyp")


def _sweep_rating_windows() -> list[int]:
    with SessionLocal() as db:
        return maintenance_service.close_stale_ratings(db)


async def _rating_sweep_loop() -> None:
    interval = settings.rating_sweep_minutes * 60
    while True:
        await asyncio.sleep(interval)
        try:
            closed = await asyncio.to_thread(_sweep_rating_windows)
            if closed:
                logger.info("Auto-closed %d stale rating window(s)", len(closed))
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - keep the sweeper alive
            logger.exception("Rating-window sweep failed")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Dev/test: create missing tables. Docker/production runs Alembic migrations
    # before startup and sets AUTO_CREATE_TABLES=false.
    if settings.secret_key == "dev-only-change-me-in-production":
        logger.warning("SECRET_KEY is using the insecure development default; set SECRET_KEY in .env")
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)
    try:
        get_ml_service().load()
        logger.info("ML model loaded from %s", settings.model_bundle_path)
    except Exception:  # noqa: BLE001 - app still boots; /analyze will retry/raise
        logger.exception("ML model failed to load — AI endpoints will error until fixed")

    sweep_task = None
    if settings.rating_sweep_minutes > 0:
        sweep_task = asyncio.create_task(_rating_sweep_loop())
        logger.info(
            "Rating-window sweeper enabled (every %s minutes, window %s hours)",
            settings.rating_sweep_minutes,
            settings.rating_window_hours,
        )
    try:
        yield
    finally:
        if sweep_task is not None:
            sweep_task.cancel()
            with suppress(asyncio.CancelledError):
                await sweep_task


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Backend for the AI-Powered Smart Complaint Classification & Automation System.\n\n"
        "Modules: authentication, complaints + AI classification, provider matching, bookings, "
        "OTP completion (email/SMS delivery), two-way ratings, notifications, admin analytics, "
        "fixed Attock zone validation, and automatic stale-rating closure."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")


@app.get("/health", tags=["System"])
def health() -> dict:
    svc = get_ml_service()
    return {"status": "ok", "ml_model_loaded": svc.is_loaded}
