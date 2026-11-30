"""Module 5 — booking lifecycle tests."""
from tests.conftest import (
    auth_headers,
    create_complaint_at_location,
    make_provider,
    register_and_login,
)


def _rank(client, token, complaint_id):
    resp = client.get(
        f"/api/v1/providers/ranked?complaint_id={complaint_id}", headers=auth_headers(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _book(client, token, complaint_id, provider_id):
    resp = client.post(
        "/api/v1/bookings",
        json={"complaint_id": complaint_id, "provider_id": provider_id},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _complaint(client, token, complaint_id):
    resp = client.get(f"/api/v1/complaints/{complaint_id}", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _booking(client, token, booking_id):
    resp = client.get(f"/api/v1/bookings/{booking_id}", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_full_booking_lifecycle(client, fake_ml):
    customer = register_and_login(client, "lifecycle-customer@example.com")["access_token"]
    provider, provider_id = make_provider(client, "lifecycle-provider@example.com", jobs=10)

    complaint_id = create_complaint_at_location(client, customer)
    _rank(client, customer, complaint_id)
    booking = _book(client, customer, complaint_id, provider_id)
    booking_id = booking["booking_id"]
    assert booking["booking_status"] == "BOOKING_PENDING"
    assert booking["complaint_status"] == "BOOKING_PENDING"

    # Provider is notified about the new request.
    notes = client.get("/api/v1/notifications", headers=auth_headers(provider["access_token"]))
    assert notes.status_code == 200
    assert any("booking" in n["title"].lower() for n in notes.json())

    # accept -> on the way -> start work -> work done
    for action, expected in (
        ("accept", "BOOKING_ACCEPTED"),
        ("on-the-way", "PROVIDER_ON_THE_WAY"),
        ("start-work", "WORK_IN_PROGRESS"),
        ("work-done", "WAITING_FOR_OTP"),
    ):
        resp = client.post(
            f"/api/v1/bookings/{booking_id}/{action}",
            headers=auth_headers(provider["access_token"]),
        )
        assert resp.status_code == 200, f"{action}: {resp.text}"
        assert resp.json()["booking_status"] == expected
        assert _complaint(client, customer, complaint_id)["status"] == expected

    otp = client.get(f"/api/v1/otp/{booking_id}", headers=auth_headers(customer))
    assert otp.status_code == 200, otp.text
    code = otp.json()["code"]
    assert len(code) == 6 and code.isdigit()

    verified = client.post(
        f"/api/v1/otp/{booking_id}/verify",
        json={"code": code},
        headers=auth_headers(provider["access_token"]),
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["booking_status"] == "COMPLETION_VERIFIED"

    # Job counted, provider freed.
    me = client.get("/api/v1/providers/me", headers=auth_headers(provider["access_token"])).json()
    assert me["availability_status"] == "available"
    assert me["completed_jobs"] == 11

    # Customer rates -> RATING_PENDING.
    rated = client.post(
        "/api/v1/ratings",
        json={"booking_id": booking_id, "rating": 5, "comment": "بہت اچھا کام"},
        headers=auth_headers(customer),
    )
    assert rated.status_code == 201, rated.text
    assert _complaint(client, customer, complaint_id)["status"] == "RATING_PENDING"

    # Provider rates -> COMPLETED (lock released).
    rated_back = client.post(
        "/api/v1/ratings",
        json={"booking_id": booking_id, "rating": 4},
        headers=auth_headers(provider["access_token"]),
    )
    assert rated_back.status_code == 201, rated_back.text
    assert _complaint(client, customer, complaint_id)["status"] == "COMPLETED"
    assert _booking(client, customer, booking_id)["booking_status"] == "COMPLETED"

    active = client.get("/api/v1/bookings/active", headers=auth_headers(customer))
    assert active.status_code == 200
    assert active.json()["has_active_booking"] is False

    summary = client.get(
        f"/api/v1/ratings/provider/{provider_id}", headers=auth_headers(customer)
    )
    assert summary.status_code == 200, summary.text
    assert summary.json()["rating_count"] == 1
    assert summary.json()["rating_average"] == 5.0


def test_reject_requeues_complaint_and_frees_provider(client, fake_ml):
    customer = register_and_login(client, "reject-customer@example.com")["access_token"]
    provider, provider_id = make_provider(client, "reject-provider@example.com")

    complaint_id = create_complaint_at_location(client, customer)
    _rank(client, customer, complaint_id)
    booking = _book(client, customer, complaint_id, provider_id)

    rejected = client.post(
        f"/api/v1/bookings/{booking['booking_id']}/reject",
        headers=auth_headers(provider["access_token"]),
    )
    assert rejected.status_code == 200, rejected.text
    body = rejected.json()
    assert body["booking_status"] == "CANCELLED"
    assert body["requeued_to"] in ("FINDING_PROVIDER", "WAITING_FOR_PROVIDER")
    assert _complaint(client, customer, complaint_id)["status"] == body["requeued_to"]

    me = client.get("/api/v1/providers/me", headers=auth_headers(provider["access_token"])).json()
    assert me["availability_status"] == "available"


def test_customer_can_cancel_before_work_starts(client, fake_ml):
    customer = register_and_login(client, "cancel-customer@example.com")["access_token"]
    _provider, provider_id = make_provider(client, "cancel-provider@example.com")

    complaint_id = create_complaint_at_location(client, customer)
    _rank(client, customer, complaint_id)
    booking = _book(client, customer, complaint_id, provider_id)

    cancelled = client.post(
        f"/api/v1/bookings/{booking['booking_id']}/cancel", headers=auth_headers(customer)
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["booking_status"] == "CANCELLED"
    assert _complaint(client, customer, complaint_id)["status"] != "BOOKING_PENDING"


def test_booking_requires_ranked_providers(client, fake_ml):
    customer = register_and_login(client, "norank-customer@example.com")["access_token"]
    _provider, provider_id = make_provider(client, "norank-provider@example.com")
    complaint_id = create_complaint_at_location(client, customer)  # FINDING_PROVIDER

    resp = client.post(
        "/api/v1/bookings",
        json={"complaint_id": complaint_id, "provider_id": provider_id},
        headers=auth_headers(customer),
    )
    assert resp.status_code == 409


def test_other_provider_cannot_act_on_booking(client, fake_ml):
    customer = register_and_login(client, "owner-customer@example.com")["access_token"]
    _provider, provider_id = make_provider(client, "owner-provider@example.com")
    intruder, _intruder_id = make_provider(client, "intruder-provider@example.com")

    complaint_id = create_complaint_at_location(client, customer)
    _rank(client, customer, complaint_id)
    booking = _book(client, customer, complaint_id, provider_id)

    resp = client.post(
        f"/api/v1/bookings/{booking['booking_id']}/accept",
        headers=auth_headers(intruder["access_token"]),
    )
    assert resp.status_code == 404


def test_provider_availability_toggle(client):
    provider, _provider_id = make_provider(client, "availability-provider@example.com", available=False)

    resp = client.patch(
        "/api/v1/providers/me/availability",
        json={"availability_status": "available"},
        headers=auth_headers(provider["access_token"]),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["availability_status"] == "available"

    resp = client.patch(
        "/api/v1/providers/me/availability",
        json={"availability_status": "offline"},
        headers=auth_headers(provider["access_token"]),
    )
    assert resp.status_code == 200
    assert resp.json()["availability_status"] == "offline"
