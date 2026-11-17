"""OTP request/response schemas (spec §4.5, §7)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

OTPChannelName = Literal["email", "sms"]


class OTPVerifyRequest(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class OTPDisplayResponse(BaseModel):
    booking_id: int
    code: str = Field(description="6-digit completion code — shown only to the booking's customer")
    expires_at: datetime
    attempts_remaining: int


class OTPDeliveryOption(BaseModel):
    channel: OTPChannelName
    destination: str = Field(description="Masked email address or phone number")
    available: bool


class OTPOptionsResponse(BaseModel):
    booking_id: int
    options: list[OTPDeliveryOption]


class OTPSendRequest(BaseModel):
    channel: OTPChannelName


class OTPSendResponse(BaseModel):
    booking_id: int
    channel: OTPChannelName
    destination: str = Field(description="Masked email address or phone number")
    provider: str = Field(description="Delivery provider used, e.g. smtp/twilio/gateway/log")
    sent: bool
    sent_at: datetime
    expires_at: datetime
    message: str


class OTPVerifyResponse(BaseModel):
    booking_id: int
    verified: bool
    booking_status: str
    complaint_status: str
    message: str
