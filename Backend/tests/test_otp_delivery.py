"""OTP delivery: choose email or SMS, then dispatch the selected channel."""
import logging

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import OTPChannel, OTPVerification
from tests.conftest import (
    advance_to_waiting_otp,
    auth_headers,
    create_complaint_at_location,
    make_provider,
    rank_and_book,
)


def _register_with_contacts(client, email: str, phone: str | None = None) -> str:
    payload = {"name": "Delivery Customer", "email": email, "password": "Passw0rd1"}
    if phone:
        payload["phone"] = phone
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()["tokens"]["access_token"]


def _waiting_booking(client, tag: str, *, phone: str | None = None):
    customer = _register_with_contacts(client, f"{tag}-delivery@example.com", phone)
    provider, provider_id = make_provider(client, f"{tag}-delivery-provider@example.com")
    complaint_id = create_complaint_at_location(client, customer)
    booking_id = rank_and_book(client, customer, complaint_id, provider_id)
    advance_to_waiting_otp(client, provider["access_token"], booking_id)
    return customer, provider, booking_id


def _otp_record(booking_id: int) -> OTPVerification:
    db = SessionLocal()
    try:
        return db.execute(
            select(OTPVerification).where(OTPVerification.booking_id == booking_id)
        ).scalars().one()
    finally:
        db.close()


def test_delivery_options_show_email_and_sms(client, fake_ml):
    customer, _provider, booking_id = _waiting_booking(
        client, "options", phone="03001234001"
    )

    resp = client.get(
        f"/api/v1/otp/{booking_id}/options", headers=auth_headers(customer)
    )
    assert resp.status_code == 200, resp.text
    options = {item["channel"]: item for item in resp.json()["options"]}
    assert set(options) == {"email", "sms"}
    assert options["email"]["available"] is True
    assert options["sms"]["available"] is True
    assert options["email"]["destination"].startswith("o***@")
    assert options["sms"]["destination"].startswith("030")
    assert "*" in options["sms"]["destination"]


def test_send_otp_via_email_logs_in_development(client, fake_ml, caplog):
    customer, _provider, booking_id = _waiting_booking(client, "email")

    displayed = client.get(f"/api/v1/otp/{booking_id}", headers=auth_headers(customer))
    code = displayed.json()["code"]

    with caplog.at_level(logging.WARNING, logger="fyp.email"):
        resp = client.post(
            f"/api/v1/otp/{booking_id}/send",
            json={"channel": "email"},
            headers=auth_headers(customer),
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["provider"] == "log"
    assert body["sent"] is True
    assert body["channel"] == "email"
    assert body["destination"].startswith("e***@")
    assert code in caplog.text

    record = _otp_record(booking_id)
    assert record.delivery_channel == OTPChannel.EMAIL
    assert record.send_count == 1
    assert record.sent_at is not None


def test_send_otp_via_sms_logs_in_development(client, fake_ml, caplog):
    customer, _provider, booking_id = _waiting_booking(
        client, "sms", phone="03001234002"
    )

    with caplog.at_level(logging.WARNING, logger="fyp.sms"):
        resp = client.post(
            f"/api/v1/otp/{booking_id}/send",
            json={"channel": "sms"},
            headers=auth_headers(customer),
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["provider"] == "log"
    assert body["channel"] == "sms"
    assert body["destination"] == "030*****002"
    assert "completion OTP" in caplog.text

    record = _otp_record(booking_id)
    assert record.delivery_channel == OTPChannel.SMS
    assert record.send_count == 1


def test_send_rejects_channel_without_destination(client, fake_ml):
    customer, _provider, booking_id = _waiting_booking(client, "noselection")

    resp = client.post(
        f"/api/v1/otp/{booking_id}/send",
        json={"channel": "sms"},
        headers=auth_headers(customer),
    )
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "CHANNEL_UNAVAILABLE"


def test_send_limit_and_regenerate_reset(client, fake_ml, monkeypatch):
    monkeypatch.setattr(settings, "otp_max_sends", 2)
    customer, _provider, booking_id = _waiting_booking(client, "limit")

    for _ in range(2):
        sent = client.post(
            f"/api/v1/otp/{booking_id}/send",
            json={"channel": "email"},
            headers=auth_headers(customer),
        )
        assert sent.status_code == 200, sent.text

    limited = client.post(
        f"/api/v1/otp/{booking_id}/send",
        json={"channel": "email"},
        headers=auth_headers(customer),
    )
    assert limited.status_code == 429
    assert limited.json()["detail"]["code"] == "OTP_SEND_LIMIT"

    # Hitting the send cap is a valid reason to regenerate; the new code gets a
    # fresh dispatch budget.
    regen = client.post(
        f"/api/v1/otp/{booking_id}/regenerate", headers=auth_headers(customer)
    )
    assert regen.status_code == 200, regen.text
    after_regen = client.post(
        f"/api/v1/otp/{booking_id}/send",
        json={"channel": "email"},
        headers=auth_headers(customer),
    )
    assert after_regen.status_code == 200, after_regen.text
    assert _otp_record(booking_id).send_count == 1


def test_sms_provider_failure_is_reported(client, fake_ml, monkeypatch):
    customer, _provider, booking_id = _waiting_booking(
        client, "smsfail", phone="03001234003"
    )
    monkeypatch.setattr(settings, "sms_provider", "twilio")
    monkeypatch.setattr(settings, "twilio_account_sid", "")
    monkeypatch.setattr(settings, "twilio_auth_token", "")
    monkeypatch.setattr(settings, "twilio_from_number", "")

    resp = client.post(
        f"/api/v1/otp/{booking_id}/send",
        json={"channel": "sms"},
        headers=auth_headers(customer),
    )
    assert resp.status_code == 502
    assert resp.json()["detail"]["code"] == "OTP_DELIVERY_FAILED"
    assert _otp_record(booking_id).send_count == 0


def test_delivery_options_are_customer_only(client, fake_ml):
    _customer, provider, booking_id = _waiting_booking(client, "provonlysend")
    resp = client.get(
        f"/api/v1/otp/{booking_id}/options",
        headers=auth_headers(provider["access_token"]),
    )
    assert resp.status_code == 403
