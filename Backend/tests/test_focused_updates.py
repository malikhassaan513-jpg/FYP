"""Regression tests for the focused priority/matching/security/integrity upgrade."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from tests.conftest import (
    LAT,
    LNG,
    URDU_TEXT,
    auth_headers,
    create_complaint_at_location,
    make_admin,
    make_provider,
    register_and_login,
)

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.rate_limit import _hits
from app.models import (
    Booking,
    BookingStatus,
    Complaint,
    ComplaintStatus,
    Provider,
    ProviderAvailability,
    ServiceRequest,
    ServiceRequestStatus,
)


def _new_complaint(client, email: str, priority: str) -> tuple[str, int]:
    token = register_and_login(client, email)["access_token"]
    created = client.post(
        "/api/v1/complaints",
        json={
            "complaint_text_urdu": URDU_TEXT,
            "category": "Plumbing Issue",
            "sub_issue": "Pipe Leak",
            "priority": priority,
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
    return token, complaint_id


def _rank(client, token: str, complaint_id: int):
    resp = client.get(
        f"/api/v1/providers/ranked?complaint_id={complaint_id}", headers=auth_headers(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _book(client, token: str, complaint_id: int, provider_id: int):
    return client.post(
        "/api/v1/bookings",
        json={"complaint_id": complaint_id, "provider_id": provider_id},
        headers=auth_headers(token),
    )


def test_higher_priority_booking_preempts_low_priority(client, fake_ml):
    _provider_token, provider_id = make_provider(client, "preempt-provider@example.com")
    low_token, low_complaint_id = _new_complaint(client, "preempt-low@example.com", "Low")

    ranked = _rank(client, low_token, low_complaint_id)
    assert any(p["provider_id"] == provider_id for p in ranked["providers"])
    low_booking = _book(client, low_token, low_complaint_id, provider_id)
    assert low_booking.status_code == 201, low_booking.text

    high_token, high_complaint_id = _new_complaint(client, "preempt-high@example.com", "High")
    # The busy provider disappears from the refreshed list, but the customer can
    # still submit the explicit provider id; priority preemption decides the winner.
    high_resp = client.get(
        f"/api/v1/providers/ranked?complaint_id={high_complaint_id}",
        headers=auth_headers(high_token),
    )
    assert high_resp.status_code == 404, high_resp.text
    assert "No provider available" in high_resp.json()["detail"]
    high_booking = _book(client, high_token, high_complaint_id, provider_id)
    assert high_booking.status_code == 201, high_booking.text

    db = SessionLocal()
    try:
        assert db.get(Booking, low_booking.json()["booking_id"]).booking_status == BookingStatus.CANCELLED
        assert db.get(Booking, high_booking.json()["booking_id"]).booking_status == BookingStatus.BOOKING_PENDING
        assert db.get(Provider, provider_id).availability_status == ProviderAvailability.BUSY
        assert db.get(Complaint, low_complaint_id).status in (
            ComplaintStatus.FINDING_PROVIDER,
            ComplaintStatus.WAITING_FOR_PROVIDER,
        )
        assert db.get(Complaint, high_complaint_id).status == ComplaintStatus.BOOKING_PENDING
    finally:
        db.close()


def test_equal_or_lower_priority_gets_refreshed_provider_list(client, fake_ml):
    _provider_token, provider_id = make_provider(client, "conflict-provider@example.com")
    high_token, high_complaint_id = _new_complaint(client, "conflict-high@example.com", "High")
    _rank(client, high_token, high_complaint_id)
    assert _book(client, high_token, high_complaint_id, provider_id).status_code == 201

    medium_token, medium_complaint_id = _new_complaint(client, "conflict-medium@example.com", "Medium")
    medium_resp = client.get(
        f"/api/v1/providers/ranked?complaint_id={medium_complaint_id}",
        headers=auth_headers(medium_token),
    )
    assert medium_resp.status_code == 404, medium_resp.text
    conflict = _book(client, medium_token, medium_complaint_id, provider_id)
    assert conflict.status_code == 409
    detail = conflict.json()["detail"]
    assert detail["code"] == "PROVIDER_NO_LONGER_AVAILABLE"
    assert "no longer available" in detail["message"]
    assert isinstance(detail["providers"], list)
    assert all(p["provider_id"] != provider_id for p in detail["providers"])


def test_provider_history_sorts_by_priority_then_time(client, fake_ml):
    provider_tokens, provider_id = make_provider(client, "history-provider@example.com")
    provider_token = provider_tokens["access_token"]
    booking_ids: dict[str, int] = {}
    for priority, email in (
        ("Low", "history-low@example.com"),
        ("High", "history-high@example.com"),
        ("Medium", "history-medium@example.com"),
    ):
        token, complaint_id = _new_complaint(client, email, priority)
        _rank(client, token, complaint_id)
        booked = _book(client, token, complaint_id, provider_id)
        assert booked.status_code == 201, booked.text
        booking_ids[priority] = booked.json()["booking_id"]
        cancelled = client.post(
            f"/api/v1/bookings/{booking_ids[priority]}/cancel", headers=auth_headers(token)
        )
        assert cancelled.status_code == 200, cancelled.text

    # Deterministic timestamps: Low is oldest, Medium is newest. Priority must win.
    db = SessionLocal()
    try:
        for priority, hour in (("Low", 10), ("High", 11), ("Medium", 12)):
            booking = db.get(Booking, booking_ids[priority])
            booking.requested_at = datetime(2026, 1, 1, hour, 0, 0)
        db.commit()
    finally:
        db.close()

    history = client.get(
        "/api/v1/bookings/history", headers=auth_headers(provider_token)
    )
    assert history.status_code == 200, history.text
    ordered = [b["priority"] for b in history.json()]
    assert ordered == ["High", "Medium", "Low"]


def test_matching_hard_filters_zone_and_radius(client, fake_ml):
    db = SessionLocal()
    try:
        db.query(Provider).delete()
        db.commit()
    finally:
        db.close()

    _provider_token, provider_id = make_provider(client, "zone-provider@example.com")
    token, complaint_id = _new_complaint(client, "zone-customer@example.com", "Medium")

    db = SessionLocal()
    try:
        provider = db.get(Provider, provider_id)
        provider.service_zones = "Rawalpindi, Islamabad"
        provider.service_area = "Islamabad"
        provider.latitude = 33.6844
        provider.longitude = 73.0479
        db.commit()
    finally:
        db.close()

    excluded_resp = client.get(
        f"/api/v1/providers/ranked?complaint_id={complaint_id}", headers=auth_headers(token)
    )
    assert excluded_resp.status_code == 404, excluded_resp.text
    assert "No provider available" in excluded_resp.json()["detail"]

    db = SessionLocal()
    try:
        provider = db.get(Provider, provider_id)
        provider.service_zones = "Attock City, Attock Kalan"
        provider.service_area = "Attock City"
        provider.latitude = LAT + 0.01
        provider.longitude = LNG + 0.01
        db.commit()
    finally:
        db.close()

    included = _rank(client, token, complaint_id)
    assert any(p["provider_id"] == provider_id for p in included["providers"])


def test_provider_becoming_available_requeues_waiting_complaint(client, fake_ml):
    provider_tokens, provider_id = make_provider(client, "requeue-provider@example.com")
    provider_token = provider_tokens["access_token"]
    token, complaint_id = _new_complaint(client, "requeue-customer@example.com", "Medium")
    _rank(client, token, complaint_id)
    booked = _book(client, token, complaint_id, provider_id)
    assert booked.status_code == 201, booked.text
    cancelled = client.post(
        f"/api/v1/bookings/{booked.json()['booking_id']}/cancel", headers=auth_headers(token)
    )
    assert cancelled.status_code == 200, cancelled.text

    # Force the waiting state directly; other test providers may still be available.
    db = SessionLocal()
    try:
        complaint = db.get(Complaint, complaint_id)
        complaint.status = ComplaintStatus.WAITING_FOR_PROVIDER
        request = db.execute(
            select(ServiceRequest).where(ServiceRequest.complaint_id == complaint_id)
        ).scalars().one()
        request.status = ServiceRequestStatus.WAITING_FOR_PROVIDER
        db.commit()
    finally:
        db.close()

    offline = client.patch(
        "/api/v1/providers/me/availability",
        json={"availability_status": "offline"},
        headers=auth_headers(provider_token),
    )
    assert offline.status_code == 200, offline.text
    available = client.patch(
        "/api/v1/providers/me/availability",
        json={"availability_status": "available"},
        headers=auth_headers(provider_token),
    )
    assert available.status_code == 200, available.text

    db = SessionLocal()
    try:
        assert db.get(Complaint, complaint_id).status == ComplaintStatus.FINDING_PROVIDER
    finally:
        db.close()


def test_admin_overdue_filter_and_field(client, fake_ml):
    admin, _admin_id = make_admin(client, "overdue-admin@example.com")
    _token, complaint_id = _new_complaint(client, "overdue-customer@example.com", "High")

    db = SessionLocal()
    try:
        complaint = db.get(Complaint, complaint_id)
        complaint.created_at = datetime.now(timezone.utc) - timedelta(hours=3)
        db.commit()
    finally:
        db.close()

    headers = auth_headers(admin["access_token"])
    overdue = client.get(
        "/api/v1/admin/complaints?priority=High&overdue=true&limit=200", headers=headers
    )
    assert overdue.status_code == 200, overdue.text
    matches = [item for item in overdue.json()["items"] if item["complaint_id"] == complaint_id]
    assert len(matches) == 1
    assert matches[0]["overdue"] is True

    not_overdue = client.get(
        "/api/v1/admin/complaints?priority=High&overdue=false&limit=200", headers=headers
    )
    assert not_overdue.status_code == 200, not_overdue.text
    assert all(item["complaint_id"] != complaint_id for item in not_overdue.json()["items"])


def test_refresh_token_revoked_after_logout(client):
    tokens = register_and_login(client, "logout-customer@example.com")
    refresh_token = tokens["refresh_token"]

    logged_out = client.post("/api/v1/auth/logout", json={"refresh_token": refresh_token})
    assert logged_out.status_code == 200, logged_out.text

    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert replay.status_code == 401
    assert replay.json()["detail"] == "Invalid or expired refresh token"


def test_login_rate_limit(client, monkeypatch):
    _hits.clear()
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    headers = {"X-Forwarded-For": "203.0.113.77"}
    try:
        for _ in range(10):
            resp = client.post(
                "/api/v1/auth/login",
                json={"identifier": "nobody@example.com", "password": "WrongPass1"},
                headers=headers,
            )
            assert resp.status_code == 401
        limited = client.post(
            "/api/v1/auth/login",
            json={"identifier": "nobody@example.com", "password": "WrongPass1"},
            headers=headers,
        )
        assert limited.status_code == 429
        assert limited.json()["detail"]["code"] == "RATE_LIMITED"
        assert limited.headers["Retry-After"].isdigit()
    finally:
        _hits.clear()
