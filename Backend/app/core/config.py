"""Application settings loaded from environment variables / .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root (FYP/) — backend lives in FYP/Backend/, model lives in FYP/Model Training/
PROJECT_ROOT = Path(__file__).resolve().parents[3]
MODEL_DIR = PROJECT_ROOT / "Model Training"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # App
    app_name: str = "AI-Powered Smart Complaint Classification & Automation System"
    debug: bool = False

    # Auth
    secret_key: str = "dev-only-change-me-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    bcrypt_rounds: int = 12
    password_reset_expire_minutes: int = 60

    # OTP completion code (spec §7)
    otp_expire_minutes: int = 15
    otp_max_attempts: int = 5
    # Maximum times one code may be dispatched via email/SMS.
    otp_max_sends: int = 5

    # OTP delivery channels. EMAIL uses the SMTP settings above. SMS supports a
    # generic JSON gateway, Twilio, or "log" (development fallback).
    sms_provider: str = "log"  # log | twilio | gateway
    sms_gateway_url: str = ""
    sms_gateway_token: str = ""
    sms_sender: str = "FYP"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""

    # Rating window automation
    rating_window_hours: int = 72
    # 0 disables the in-process sweeper; cron can run app.scripts.close_stale_ratings.
    rating_sweep_minutes: int = 0

    # Initial admin account (created by app.scripts.seed_admin)
    admin_email: str = "admin@fyp.com"
    admin_password: str = "Admin1234"

    # Email/SMTP — placeholder for now. When smtp_host is empty, reset links are
    # logged instead of emailed, so the flow is fully testable without a mail server.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = "no-reply@fyp.local"
    frontend_reset_url: str = "http://localhost:3000/reset-password"

    # Database
    database_url: str = "sqlite:///./fyp.db"
    # Dev/test convenience: create missing tables at startup. Production/Docker
    # sets AUTO_CREATE_TABLES=false and relies on Alembic migrations.
    auto_create_tables: bool = True

    # ML — points at the trained bundle from Phase 1
    model_bundle_path: Path = MODEL_DIR / "model_bundle.pkl"
    model_preprocess_path: Path = MODEL_DIR / "preprocess.py"
    priority_model_path: Path = MODEL_DIR / "final_model.joblib"
    model_version: str = "logreg-tfidf-v1"
    priority_model: str = "svm"  # "svm" uses final_model.joblib, "bundle" uses legacy clf_pri

    # Matching
    radius_km: float = 15.0

    # SLA thresholds (hours) for overdue complaint detection
    sla_high_hours: int = 2
    sla_medium_hours: int = 24
    sla_low_hours: int = 72

    # Security
    rate_limit_enabled: bool = True

    # CORS (comma-separated origins in .env)
    cors_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://127.0.0.1:4173,"
        "http://localhost:8080,http://127.0.0.1:8080"
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
