"""SMS delivery for completion OTPs.

Three providers are supported, selected with ``SMS_PROVIDER``:

* ``log``     — development fallback: the message is written to the API log.
* ``twilio``  — Twilio Messages API (set TWILIO_ACCOUNT_SID/AUTH_TOKEN/FROM_NUMBER).
* ``gateway`` — generic JSON webhook (set SMS_GATEWAY_URL, optional token).

Real provider failures raise :class:`SMSDeliveryError` so the API can return a
clear delivery error instead of silently pretending the message was sent.
"""
import base64
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from app.core.config import settings

logger = logging.getLogger("fyp.sms")


class SMSDeliveryError(RuntimeError):
    """Raised when the configured SMS provider cannot dispatch the message."""


def _message(code: str, expires_minutes: int) -> str:
    return (
        f"{settings.sms_sender}: Your completion OTP is {code}. "
        f"Valid for {expires_minutes} minutes. Share it only after the work is complete."
    )


def _send_twilio(to_phone: str, body: str) -> None:
    sid = settings.twilio_account_sid
    token = settings.twilio_auth_token
    sender = settings.twilio_from_number
    if not (sid and token and sender):
        raise SMSDeliveryError(
            "Twilio is selected but TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN or TWILIO_FROM_NUMBER is missing"
        )

    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    payload = urllib.parse.urlencode({"To": to_phone, "From": sender, "Body": body}).encode()
    request = urllib.request.Request(url, data=payload, method="POST")
    credentials = base64.b64encode(f"{sid}:{token}".encode()).decode()
    request.add_header("Authorization", f"Basic {credentials}")
    request.add_header("Content-Type", "application/x-www-form-urlencoded")

    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            if response.status >= 300:
                raise SMSDeliveryError(f"Twilio returned HTTP {response.status}")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
        raise SMSDeliveryError(f"Twilio request failed: {exc}") from exc


def _send_gateway(to_phone: str, body: str) -> None:
    if not settings.sms_gateway_url:
        raise SMSDeliveryError("SMS_PROVIDER=gateway but SMS_GATEWAY_URL is not set")

    payload = json.dumps(
        {"to": to_phone, "message": body, "sender": settings.sms_sender}
    ).encode("utf-8")
    request = urllib.request.Request(settings.sms_gateway_url, data=payload, method="POST")
    request.add_header("Content-Type", "application/json")
    if settings.sms_gateway_token:
        request.add_header("Authorization", f"Bearer {settings.sms_gateway_token}")

    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            if response.status >= 300:
                raise SMSDeliveryError(f"SMS gateway returned HTTP {response.status}")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
        raise SMSDeliveryError(f"SMS gateway request failed: {exc}") from exc


def send_otp(to_phone: str, code: str, expires_minutes: int) -> str:
    """Send the completion OTP by SMS. Returns the provider label used."""
    provider = settings.sms_provider.strip().lower()
    body = _message(code, expires_minutes)

    if provider == "log":
        logger.warning("SMS provider is 'log'; OTP SMS for %s: %s", to_phone, body)
        return "log"
    if provider == "twilio":
        _send_twilio(to_phone, body)
        return "twilio"
    if provider == "gateway":
        _send_gateway(to_phone, body)
        return "gateway"
    raise SMSDeliveryError(f"Unknown SMS_PROVIDER: {settings.sms_provider!r}")
