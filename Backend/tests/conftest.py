"""Shared pytest fixtures — runs against an isolated temporary SQLite database."""
import os
import tempfile
from pathlib import Path

# Must be set BEFORE app modules import settings.
_TMP_DIR = Path(tempfile.mkdtemp(prefix="fyp_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'test.db').as_posix()}"
os.environ.setdefault("SECRET_KEY", "test-secret-key-0123456789abcdef0123456789abcdef")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Provider,
    ProviderAvailability,
    ProviderVerification,
    User,
    UserRole,
    UserStatus,
)
from app.services import complaint_service  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c
        db = SessionLocal()
        try:
            for table in Base.metadata.sorted_tables:
                db.execute(delete(table))
            db.commit()
        finally:
            db.close()


class FakeML:
    """Deterministic stand-in so API-flow tests never depend on model accuracy."""

    def classify(self, text: str) -> dict:
        return {
            "category": "Plumbing Issue",
            "sub_issue": "Pipe Leak",
            "priority": "Medium",
            "department": "Plumbing Department",
            "confidence": 0.91,
        }

    def analysis_meta(self) -> dict:
        return {"model_version": "test"}


@pytest.fixture()
def fake_ml(monkeypatch):
    fake = FakeML()
    monkeypatch.setattr(complaint_service, "get_ml_service", lambda: fake)
    return fake


def register(client: TestClient, email: str, role: str = "customer", password: str = "Passw0rd1"):
    return client.post(
        "/api/v1/auth/register",
        json={"name": "Test User", "email": email, "password": password, "role": role},
    )


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def register_and_login(client: TestClient, email: str, role: str = "customer") -> dict:
    resp = register(client, email, role=role)
    assert resp.status_code == 201, resp.text
    return resp.json()["tokens"]


URDU_TEXT = "ہمارے گھر کی پانی کی پائپ لیک ہو رہی ہے۔"

LAT, LNG = 33.7686, 72.3609


def make_provider(
    client: TestClient,
    email: str,
    *,
    name: str = "Test Plumber",
    service_type: str = "Plumbing",
    available: bool = True,
    rating: float = 4.5,
    jobs: int = 10,
    years: int = 5,
) -> tuple[dict, int]:
    """Register a provider user and link a Provider row (test-only shortcut)."""
    tokens = register_and_login(client, email, role="provider")
    me = client.get("/api/v1/auth/me", headers=auth_headers(tokens["access_token"]))
    assert me.status_code == 200, me.text
    user_id = me.json()["user_id"]

    db = SessionLocal()
    try:
        provider = Provider(
            user_id=user_id,
            name=name,
            phone="03001234567",
            service_type=service_type,
            skills="Pipe Repair, Leak Fix",
            experience_years=years,
            latitude=LAT + 0.01,
            longitude=LNG + 0.01,
            service_area="Attock",
            hourly_rate=600.0,
            availability_status=(
                ProviderAvailability.AVAILABLE if available else ProviderAvailability.OFFLINE
            ),
            rating_average=rating,
            completed_jobs=jobs,
            verification_status=ProviderVerification.VERIFIED,
        )
        db.add(provider)
        db.commit()
        db.refresh(provider)
        return tokens, provider.provider_id
    finally:
        db.close()


def create_complaint_at_location(client: TestClient, token: str) -> int:
    """Create a complaint and confirm its location (FINDING_PROVIDER)."""
    created = client.post(
        "/api/v1/complaints",
        json={
            "complaint_text_urdu": URDU_TEXT,
            "category": "Plumbing Issue",
            "sub_issue": "Pipe Leak",
            "priority": "Medium",
        },
        headers=auth_headers(token),
    )
    assert created.status_code == 201, created.text
    complaint_id = created.json()["complaint_id"]
    located = client.patch(
        f"/api/v1/complaints/{complaint_id}/location",
        json={"latitude": LAT, "longitude": LNG, "area": "Attock"},
        headers=auth_headers(token),
    )
    assert located.status_code == 200, located.text
    return complaint_id


def book_first_provider(client: TestClient, customer_token: str, complaint_id: int) -> tuple[int, int]:
    """Rank providers, book the first one, and return (booking_id, provider_id)."""
    ranked = client.get(
        f"/api/v1/providers/ranked?complaint_id={complaint_id}",
        headers=auth_headers(customer_token),
    )
    assert ranked.status_code == 200, ranked.text
    provider_id = ranked.json()["providers"][0]["provider_id"]
    booked = client.post(
        "/api/v1/bookings",
        json={"complaint_id": complaint_id, "provider_id": provider_id},
        headers=auth_headers(customer_token),
    )
    assert booked.status_code == 201, booked.text
    return booked.json()["booking_id"], provider_id


def rank_and_book(
    client: TestClient, customer_token: str, complaint_id: int, provider_id: int
) -> int:
    """Rank providers (state transition) then book the explicitly chosen provider."""
    ranked = client.get(
        f"/api/v1/providers/ranked?complaint_id={complaint_id}",
        headers=auth_headers(customer_token),
    )
    assert ranked.status_code == 200, ranked.text
    ids = [p["provider_id"] for p in ranked.json()["providers"]]
    assert provider_id in ids, f"provider {provider_id} not offered: {ids}"
    booked = client.post(
        "/api/v1/bookings",
        json={"complaint_id": complaint_id, "provider_id": provider_id},
        headers=auth_headers(customer_token),
    )
    assert booked.status_code == 201, booked.text
    return booked.json()["booking_id"]


ADMIN_PASSWORD = "Admin1234"


def make_admin(client: TestClient, email: str = "test-admin@example.com") -> tuple[dict, int]:
    """Provision an admin directly (admins cannot self-register)."""
    db = SessionLocal()
    try:
        user = User(
            name="Test Admin",
            email=email,
            password_hash=hash_password(ADMIN_PASSWORD),
            role=UserRole.ADMIN,
            status=UserStatus.ACTIVE,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = user.user_id
    finally:
        db.close()

    login = client.post("/api/v1/auth/login", json={"identifier": email, "password": ADMIN_PASSWORD})
    assert login.status_code == 200, login.text
    return login.json()["tokens"], user_id


def advance_to_waiting_otp(client: TestClient, provider_token: str, booking_id: int) -> None:
    for action in ("accept", "on-the-way", "start-work", "work-done"):
        resp = client.post(
            f"/api/v1/bookings/{booking_id}/{action}",
            headers=auth_headers(provider_token),
        )
        assert resp.status_code == 200, f"{action}: {resp.text}"
