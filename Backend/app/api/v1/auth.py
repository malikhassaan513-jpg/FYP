"""Auth endpoints (Module 1)."""
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import rate_limit
from app.models import User
from app.schemas.auth import (
    AuthResponse,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    ProfileResponse,
    ProfileUpdate,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenPair,
    UserResponse,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    return auth_service.register(db, payload)


@router.post("/login", response_model=AuthResponse, dependencies=[Depends(rate_limit("login", 10, 60))])
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    return auth_service.login(db, payload)


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenPair:
    return auth_service.refresh(db, payload.refresh_token)


@router.post("/logout", response_model=MessageResponse)
def logout(payload: LogoutRequest | None = None, db: Session = Depends(get_db)) -> MessageResponse:
    """Logout by revoking the provided refresh token."""
    if payload and payload.refresh_token:
        auth_service.logout(db, payload.refresh_token)
    return MessageResponse(message="Logged out")


@router.post("/forgot-password", response_model=MessageResponse, dependencies=[Depends(rate_limit("forgot-password", 5, 300))])
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)) -> MessageResponse:
    return MessageResponse(message=auth_service.request_password_reset(db, payload))


@router.post("/reset-password", response_model=MessageResponse, dependencies=[Depends(rate_limit("reset-password", 5, 300))])
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)) -> MessageResponse:
    auth_service.reset_password(db, payload)
    return MessageResponse(message="Password has been reset. You can now log in.")


@router.get("/me", response_model=ProfileResponse)
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProfileResponse:
    return auth_service.get_profile(db, user)


@router.patch("/me", response_model=ProfileResponse)
def update_me(
    payload: ProfileUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    return auth_service.update_profile(db, user, payload)
