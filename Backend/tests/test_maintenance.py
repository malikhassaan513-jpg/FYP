"""Automatic closure of expired rating windows."""
from datetime import datetime, timedelta, timezone

from app.core.database import SessionLocal
from app.models import Booking, BookingStatus, Complaint, ComplaintStatus
from app.services import maintenance_service
from tests.conftest import (
    advance_to_waiting_otp,
    auth_headers,
    create_complaint_at_location,
    make_provider,
    rank_and_book,
)


def _verified_booking(client, tag: str):
    customer = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Maintenance Customer",
            "email": f"{tag}-maintenance@example.com",
            "password": "Passw0rd1",
        },
    )
    assert customer.status_code == 201, customer.text
    token = customer.json()["tokens"]["access_token"]
    provider, provider_id = make_provider(
        client, f"{tag}-maintenance-provider@example.com"
    )
    complaint_id = create_complaint_at_location(client, token)
    booking_id = rank_and_book(client, token, complaint_id, provider_id)
    advance_to_waiting_otp(client, provider["access_token"], booking_id)
    code = client.get(f"/api/v1/otp/{booking_id}", headers=auth_headers(token)).json()["code"]
    verified = client.post(
        f"/api/v1/otp/{booking_id}/verify",
        json={"code": code},
        headers=auth_headers(provider["access_token"]),
    )
    assert verified.status_code == 200, verified.text
    return token, booking_id, complaint_id


def _backdate(booking_id: int, hours: int) -> None:
    with SessionLocal() as db:
        booking = db.get(Booking, booking_id)
        booking.completed_at = datetime.now(timezone.utc) - timedelta(hours=hours)
        db.commit()


def test_stale_rating_window_is_closed_and_lock_released(client, fake_ml):
    token, booking_id, complaint_id = _verified_booking(client, "stale")
    _backdate(booking_id, 100)

    with SessionLocal() as db:
        closed = maintenance_service.close_stale_ratings(db, window_hours=72)
    assert booking_id in closed

    with SessionLocal() as db:
        assert db.get(Booking, booking_id).booking_status == BookingStatus.COMPLETED
        assert db.get(Complaint, complaint_id).status == ComplaintStatus.COMPLETED

    active = client.get("/api/v1/complaints/active", headers=auth_headers(token))
    assert active.status_code == 200, active.text
    assert active.json()["has_active"] is False


def test_fresh_rating_window_is_not_closed(client, fake_ml):
    _token, booking_id, complaint_id = _verified_booking(client, "fresh")

    with SessionLocal() as db:
        closed = maintenance_service.close_stale_ratings(db, window_hours=72)
    assert booking_id not in closed

    with SessionLocal() as db:
        assert db.get(Booking, booking_id).booking_status == BookingStatus.COMPLETION_VERIFIED
        assert db.get(Complaint, complaint_id).status == ComplaintStatus.COMPLETION_VERIFIED
