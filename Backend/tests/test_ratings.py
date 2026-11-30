"""Module 7 — two-way rating rules."""
import pytest

from tests.conftest import (
    advance_to_waiting_otp,
    auth_headers,
    create_complaint_at_location,
    make_provider,
    rank_and_book,
    register_and_login,
)


def _completed_booking(client, fake_ml, tag: str):
    customer = register_and_login(client, f"{tag}-rate-customer@example.com")["access_token"]
    provider, provider_id = make_provider(client, f"{tag}-rate-provider@example.com")
    complaint_id = create_complaint_at_location(client, customer)
    booking_id = rank_and_book(client, customer, complaint_id, provider_id)
    advance_to_waiting_otp(client, provider["access_token"], booking_id)
    code = client.get(f"/api/v1/otp/{booking_id}", headers=auth_headers(customer)).json()["code"]
    verified = client.post(
        f"/api/v1/otp/{booking_id}/verify",
        json={"code": code},
        headers=auth_headers(provider["access_token"]),
    )
    assert verified.status_code == 200, verified.text
    return customer, provider, booking_id, complaint_id, provider_id


def test_rating_before_completion_is_rejected(client, fake_ml):
    customer = register_and_login(client, "premature-rate-customer@example.com")["access_token"]
    _provider, provider_id = make_provider(client, "premature-rate-provider@example.com")
    complaint_id = create_complaint_at_location(client, customer)
    booking_id = rank_and_book(client, customer, complaint_id, provider_id)

    resp = client.post(
        "/api/v1/ratings",
        json={"booking_id": booking_id, "rating": 5},
        headers=auth_headers(customer),
    )
    assert resp.status_code == 409


def test_duplicate_rating_is_rejected(client, fake_ml):
    customer, _provider, booking_id, _cid, _pid = _completed_booking(client, fake_ml, "dupe")

    first = client.post(
        "/api/v1/ratings",
        json={"booking_id": booking_id, "rating": 5, "comment": "زبردست"},
        headers=auth_headers(customer),
    )
    assert first.status_code == 201, first.text

    second = client.post(
        "/api/v1/ratings",
        json={"booking_id": booking_id, "rating": 4},
        headers=auth_headers(customer),
    )
    assert second.status_code == 409


@pytest.mark.parametrize("value", [0, 6])
def test_rating_range_is_validated(client, fake_ml, value):
    customer = register_and_login(client, f"range-{value}-customer@example.com")["access_token"]
    resp = client.post(
        "/api/v1/ratings",
        json={"booking_id": 1, "rating": value},
        headers=auth_headers(customer),
    )
    assert resp.status_code == 422


def test_provider_rating_summary(client, fake_ml):
    customer, _provider, booking_id, _cid, provider_id = _completed_booking(client, fake_ml, "summary")
    rated = client.post(
        "/api/v1/ratings",
        json={"booking_id": booking_id, "rating": 4, "comment": "اچھا کام"},
        headers=auth_headers(customer),
    )
    assert rated.status_code == 201, rated.text

    summary = client.get(
        f"/api/v1/ratings/provider/{provider_id}", headers=auth_headers(customer)
    )
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["rating_count"] >= 1
    assert body["rating_average"] >= 1
    assert body["ratings"][0]["comment"] == "اچھا کام"
