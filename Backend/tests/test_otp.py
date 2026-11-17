"""Module 6 — OTP generation, storage, verification and locking."""
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import OTPVerification
from tests.conftest import (
    advance_to_waiting_otp,
    auth_headers,
    create_complaint_at_location,
    make_provider,
    rank_and_book,
    register_and_login,
)


def _waiting_booking(client, fake_ml, tag: str):
    customer = register_and_login(client, f"{tag}-otp-customer@example.com")["access_token"]
    provider, provider_id = make_provider(client, f"{tag}-otp-provider@example.com")
    complaint_id = create_complaint_at_location(client, customer)
    booking_id = rank_and_book(client, customer, complaint_id, provider_id)
    advance_to_waiting_otp(client, provider["access_token"], booking_id)
    return customer, provider, booking_id


def _wrong(code: str) -> str:
    return ("1" if code[0] != "1" else "2") + code[1:]


def test_otp_is_stored_hashed_only(client, fake_ml):
    customer, _provider, booking_id = _waiting_booking(client, fake_ml, "hash")

    displayed = client.get(f"/api/v1/otp/{booking_id}", headers=auth_headers(customer))
    assert displayed.status_code == 200, displayed.text
    code = displayed.json()["code"]

    db = SessionLocal()
    try:
        record = db.execute(
            select(OTPVerification).where(OTPVerification.booking_id == booking_id)
        ).scalars().first()
        assert record is not None
        assert record.otp_hash != code
        assert len(record.otp_hash) == 64
        assert code not in record.otp_hash
    finally:
        db.close()


def test_otp_display_is_customer_only(client, fake_ml):
    _customer, provider, booking_id = _waiting_booking(client, fake_ml, "provonly")

    resp = client.get(f"/api/v1/otp/{booking_id}", headers=auth_headers(provider["access_token"]))
    assert resp.status_code == 403


def test_otp_verify_rejected_before_work_done(client, fake_ml):
    customer = register_and_login(client, "early-otp-customer@example.com")["access_token"]
    provider, _provider_id = make_provider(client, "early-otp-provider@example.com")
    complaint_id = create_complaint_at_location(client, customer)
    booking_id = rank_and_book(client, customer, complaint_id, _provider_id)

    accepted = client.post(
        f"/api/v1/bookings/{booking_id}/accept", headers=auth_headers(provider["access_token"])
    )
    assert accepted.status_code == 200, accepted.text

    code = client.get(f"/api/v1/otp/{booking_id}", headers=auth_headers(customer)).json()["code"]
    resp = client.post(
        f"/api/v1/otp/{booking_id}/verify",
        json={"code": code},
        headers=auth_headers(provider["access_token"]),
    )
    assert resp.status_code == 409


def test_wrong_otp_attempts_then_lock_and_regenerate(client, fake_ml):
    customer, provider, booking_id = _waiting_booking(client, fake_ml, "lock")
    code = client.get(f"/api/v1/otp/{booking_id}", headers=auth_headers(customer)).json()["code"]
    bad = _wrong(code)

    # First four wrong attempts -> 400, fifth -> 423 LOCKED.
    for attempt in range(1, settings.otp_max_attempts):
        resp = client.post(
            f"/api/v1/otp/{booking_id}/verify",
            json={"code": bad},
            headers=auth_headers(provider["access_token"]),
        )
        assert resp.status_code == 400, f"attempt {attempt}: {resp.text}"
        assert resp.json()["detail"]["attempts_remaining"] == settings.otp_max_attempts - attempt

    locked = client.post(
        f"/api/v1/otp/{booking_id}/verify",
        json={"code": bad},
        headers=auth_headers(provider["access_token"]),
    )
    assert locked.status_code == 423
    assert locked.json()["detail"]["code"] == "OTP_LOCKED"

    # Customer regenerates after the lock.
    regen = client.post(f"/api/v1/otp/{booking_id}/regenerate", headers=auth_headers(customer))
    assert regen.status_code == 200, regen.text
    new_code = regen.json()["code"]
    assert new_code != code

    ok = client.post(
        f"/api/v1/otp/{booking_id}/verify",
        json={"code": new_code},
        headers=auth_headers(provider["access_token"]),
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["verified"] is True
    assert ok.json()["complaint_status"] == "COMPLETION_VERIFIED"


def test_regenerate_rejected_while_code_still_valid(client, fake_ml):
    customer, _provider, booking_id = _waiting_booking(client, fake_ml, "valid")

    resp = client.post(f"/api/v1/otp/{booking_id}/regenerate", headers=auth_headers(customer))
    assert resp.status_code == 409
