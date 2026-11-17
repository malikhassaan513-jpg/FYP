"""Email delivery for password resets and completion OTPs.

With no SMTP server configured (the default in development), messages are
logged instead of sent, so the flow stays testable end-to-end. Drop real SMTP
credentials into .env to send actual mail — no code changes needed.
"""
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger("fyp.email")


def send_password_reset(to_email: str, reset_url: str) -> None:
    if not settings.smtp_host:
        # Development fallback — surfaced in logs for testing.
        logger.warning("SMTP not configured; password reset link for %s: %s", to_email, reset_url)
        return

    message = EmailMessage()
    message["Subject"] = "Reset your password"
    message["From"] = settings.email_from
    message["To"] = to_email
    message.set_content(
        "We received a request to reset your password.\n\n"
        f"Reset it here (valid for {settings.password_reset_expire_minutes} minutes):\n{reset_url}\n\n"
        "If you did not request this, you can safely ignore this email."
    )

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
        server.starttls()
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(message)


def send_otp(to_email: str, code: str, expires_minutes: int) -> str:
    """Send the completion OTP by email. Returns the provider label used."""
    if not settings.smtp_host:
        # Development fallback — surfaced in logs for testing.
        logger.warning(
            "SMTP not configured; OTP email for %s is %s (valid %s minutes)",
            to_email,
            code,
            expires_minutes,
        )
        return "log"

    message = EmailMessage()
    message["Subject"] = "Your completion OTP"
    message["From"] = settings.email_from
    message["To"] = to_email
    message.set_content(
        f"Your 6-digit completion code is: {code}\n\n"
        f"It is valid for {expires_minutes} minutes.\n"
        "Share this code with the provider only after the work is complete.\n\n"
        "If you did not request this, you can ignore this email."
    )

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
        server.starttls()
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(message)
    return "smtp"
