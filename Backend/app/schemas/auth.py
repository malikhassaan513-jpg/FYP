"""Authentication request/response schemas."""
import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.user import UserRole, UserStatus

_PHONE_RE = re.compile(r"^\+?[0-9]{7,15}$")


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    # Either email or phone is required (validated below). The database allows
    # accounts that use a phone number instead of an email.
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=20)
    password: str = Field(min_length=8, max_length=72)
    # Admin is intentionally excluded — admin accounts are provisioned by the system.
    role: Literal["customer", "provider"] = "customer"

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be empty")
        return v

    @field_validator("phone")
    @classmethod
    def _check_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        if not _PHONE_RE.match(v):
            raise ValueError("Phone must be 7-15 digits, optionally starting with +")
        return v

    @field_validator("password")
    @classmethod
    def _strong_enough(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 bytes")
        if not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
            raise ValueError("Password must contain at least one letter and one digit")
        return v

    @model_validator(mode="after")
    def _require_contact(self) -> "RegisterRequest":
        if not self.email and not self.phone:
            raise ValueError("Provide either an email or a phone number")
        return self


class LoginRequest(BaseModel):
    """Accepts an email or a phone number as the identifier.

    Also accepts common frontend field names: email, phone, username.
    """

    identifier: str | None = Field(default=None, min_length=3, max_length=255)
    email: str | None = None
    phone: str | None = None
    username: str | None = None
    password: str

    @model_validator(mode="after")
    def _resolve_identifier(self) -> "LoginRequest":
        if self.identifier and self.identifier.strip():
            self.identifier = self.identifier.strip()
            return self
        for candidate in (self.email, self.phone, self.username):
            if candidate and str(candidate).strip():
                self.identifier = str(candidate).strip()
                return self
        raise ValueError("Provide identifier, email, phone, or username")



class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    """Optional; reserved for token revocation once a deny-list is added."""

    refresh_token: str | None = None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    name: str
    email: EmailStr | None = None
    phone: str | None = None
    role: UserRole
    status: UserStatus
    created_at: datetime


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Access-token lifetime in seconds")


class AuthResponse(BaseModel):
    user: UserResponse
    tokens: TokenPair
    # Convenience top-level aliases for frontend clients that expect flat token fields.
    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str | None = None
    token: str | None = None

    @model_validator(mode="after")
    def _fill_token_aliases(self) -> "AuthResponse":
        if self.tokens:
            self.access_token = self.access_token or self.tokens.access_token
            self.refresh_token = self.refresh_token or self.tokens.refresh_token
            self.token_type = self.token_type or self.tokens.token_type
            self.token = self.token or self.tokens.access_token
        return self


# --- Profile -----------------------------------------------------------------

class ProfileUpdate(BaseModel):
    """Customers edit name/phone/address; providers edit name/phone/service_area."""

    name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=255)      # customer
    city: str | None = Field(default=None, max_length=100)         # customer
    area: str | None = Field(default=None, max_length=100)         # customer
    service_area: str | None = Field(default=None, max_length=120)  # provider


class ProfileResponse(UserResponse):
    address: str | None = None
    city: str | None = None
    area: str | None = None
    service_area: str | None = None


# --- Password reset ----------------------------------------------------------

class ForgotPasswordRequest(BaseModel):
    identifier: str | None = Field(default=None, min_length=3, max_length=255)
    email: str | None = None
    phone: str | None = None
    username: str | None = None

    @model_validator(mode="after")
    def _resolve_identifier(self) -> "ForgotPasswordRequest":
        if self.identifier and self.identifier.strip():
            self.identifier = self.identifier.strip()
            return self
        for candidate in (self.email, self.phone, self.username):
            if candidate and str(candidate).strip():
                self.identifier = str(candidate).strip()
                return self
        raise ValueError("Provide identifier, email, phone, or username")


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10)
    new_password: str = Field(min_length=8, max_length=72)

    @field_validator("new_password")
    @classmethod
    def _strong_enough(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 bytes")
        if not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
            raise ValueError("Password must contain at least one letter and one digit")
        return v


class MessageResponse(BaseModel):
    message: str
