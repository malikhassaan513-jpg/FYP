"""Authentication business logic: registration, login, refresh, profile, password reset."""
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    fake_verify,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models import Customer, PasswordResetToken, User, UserRole, UserStatus
from app.schemas.auth import (
    AuthResponse,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileResponse,
    ProfileUpdate,
    RegisterRequest,
    ResetPasswordRequest,
    TokenPair,
    UserResponse,
)
from app.services.email_service import send_password_reset

_INVALID_CREDENTIALS = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials"
)
_RESET_REQUESTED = "If the account exists, a password reset link has been sent."


def _token_pair(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_access_token(user.user_id, user.role.value),
        refresh_token=create_refresh_token(user.user_id, user.role.value),
        expires_in=settings.access_token_expire_minutes * 60,
    )


# --- Registration / login ----------------------------------------------------

def register(db: Session, payload: RegisterRequest) -> AuthResponse:
    conditions = []
    if payload.email:
        conditions.append(User.email == payload.email)
    if payload.phone:
        conditions.append(User.phone == payload.phone)
    if conditions and db.execute(select(User).where(or_(*conditions))).scalars().first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email or phone is already registered")

    user = User(
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        role=UserRole(payload.role),
        status=UserStatus.ACTIVE,
    )
    db.add(user)
    try:
        db.flush()  # assigns user_id
        if user.role == UserRole.CUSTOMER:
            db.add(Customer(user_id=user.user_id))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email or phone is already registered")

    db.refresh(user)
    return AuthResponse(user=UserResponse.model_validate(user), tokens=_token_pair(user))


def login(db: Session, payload: LoginRequest) -> AuthResponse:
    identifier = payload.identifier.strip()
    user = db.execute(
        select(User).where(or_(User.email == identifier, User.phone == identifier))
    ).scalars().first()
    if user is None:
        fake_verify(payload.password)  # equalize timing; do not reveal account existence
        raise _INVALID_CREDENTIALS
    if not verify_password(payload.password, user.password_hash):
        raise _INVALID_CREDENTIALS
    if user.status != UserStatus.ACTIVE:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is not active")

    return AuthResponse(user=UserResponse.model_validate(user), tokens=_token_pair(user))


def refresh(db: Session, refresh_token: str) -> TokenPair:
    try:
        payload = decode_token(refresh_token, expected_type="refresh")
        user_id = int(payload["sub"])
    except Exception:  # noqa: BLE001 - any decode failure maps to 401
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token")

    user = db.get(User, user_id)
    if user is None or user.status != UserStatus.ACTIVE:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token")
    return _token_pair(user)


# --- Profile -----------------------------------------------------------------

def _profile(db: Session, user: User) -> ProfileResponse:
    resp = ProfileResponse.model_validate(user)
    if user.customer is not None:
        resp.address = user.customer.address
        resp.city = user.customer.city
        resp.area = user.customer.area
    return resp


def get_profile(db: Session, user: User) -> ProfileResponse:
    return _profile(db, user)


def update_profile(db: Session, user: User, payload: ProfileUpdate) -> ProfileResponse:
    data = payload.model_dump(exclude_unset=True)

    if data.get("phone") and data["phone"] != user.phone:
        taken = db.execute(select(User).where(User.phone == data["phone"])).scalars().first()
        if taken is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Phone is already registered")

    for field in ("name", "phone"):
        if field in data:
            setattr(user, field, data[field])

    if user.customer is not None:
        for field in ("address", "city", "area"):
            if field in data:
                setattr(user.customer, field, data[field])

    db.commit()
    db.refresh(user)
    return _profile(db, user)


# --- Password reset ----------------------------------------------------------

def request_password_reset(db: Session, payload: ForgotPasswordRequest) -> str:
    identifier = payload.identifier.strip()
    user = db.execute(
        select(User).where(or_(User.email == identifier, User.phone == identifier))
    ).scalars().first()

    if user is not None and user.email:
        token = generate_opaque_token()
        db.add(
            PasswordResetToken(
                user_id=user.user_id,
                token_hash=hash_token(token),
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=settings.password_reset_expire_minutes),
            )
        )
        db.commit()
        send_password_reset(user.email, f"{settings.frontend_reset_url}?token={token}")

    # Always the same response — never reveal whether the account exists.
    return _RESET_REQUESTED


def reset_password(db: Session, payload: ResetPasswordRequest) -> None:
    record = db.execute(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(payload.token))
    ).scalars().first()

    if record is None or record.used:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or already-used reset token")

    expires_at = record.expires_at
    if expires_at.tzinfo is None:  # SQLite returns naive datetimes
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token has expired")

    user = db.get(User, record.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reset token")

    user.password_hash = hash_password(payload.new_password)
    record.used = True  # single-use
    db.commit()
