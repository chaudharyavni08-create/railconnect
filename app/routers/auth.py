import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, update
from sqlmodel import Session, select

from app.config import settings
from app.database import get_session, immediate_write_session
from app.dependencies import AuthContext, get_auth_context
from app.models import PasswordResetToken, RevokedToken, User, utcnow
from app.schemas import (
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    MessageResponse,
    ResetPasswordRequest,
    TokenResponse,
    UserLogin,
    UserPublic,
    UserRegister,
)
from app.security import (
    create_access_token,
    generate_reset_token,
    hash_password,
    hash_reset_token,
    verify_password,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def register_user(payload: UserRegister, session: Session = Depends(get_session)) -> User:
    """Register a new passenger account."""
    existing = session.exec(select(User).where(User.email == payload.email)).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        full_name=payload.full_name,
        email=payload.email,
        hashed_password=hash_password(payload.password),
        role="passenger",
        is_active=True,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
def login_user(payload: UserLogin, session: Session = Depends(get_session)) -> TokenResponse:
    """Authenticate a user and issue a signed JWT access token."""
    user = session.exec(select(User).where(User.email == payload.email)).first()
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )

    token, _jti, _exp = create_access_token(
        user_id=user.id,  # type: ignore[arg-type]
        email=user.email,
        role=user.role,
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserPublic.model_validate(user),
    )


@router.post("/logout", response_model=MessageResponse)
def logout_user(
    auth: AuthContext = Depends(get_auth_context),
    session: Session = Depends(get_session),
) -> MessageResponse:
    """Revoke the current JWT token on the server so it cannot be reused."""
    now = utcnow()
    # Prune already-expired tokens from the revocation table
    session.exec(delete(RevokedToken).where(RevokedToken.expires_at < now))

    existing = session.exec(
        select(RevokedToken).where(RevokedToken.jti == auth.token_jti)
    ).first()
    if existing is None:
        expires_at = datetime.fromtimestamp(auth.token_exp_ts, tz=timezone.utc)
        session.add(
            RevokedToken(
                jti=auth.token_jti,
                expires_at=expires_at,
                revoked_at=now,
            )
        )
    session.commit()
    return MessageResponse(message="Logged out successfully. Token has been revoked.")


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    session: Session = Depends(get_session),
) -> ForgotPasswordResponse:
    """
    Initiate a password reset flow with a simulated development email.
    Always returns a generic response to prevent account enumeration.
    """
    user = session.exec(select(User).where(User.email == payload.email)).first()
    dev_token: str | None = None

    if user is not None and user.is_active:
        now = utcnow()
        # Invalidate prior unused reset tokens for this user
        session.exec(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.is_used == False,  # noqa: E712
            )
            .values(is_used=True, used_at=now)
        )

        raw_token, token_hash = generate_reset_token()
        expires_at = now + timedelta(minutes=settings.RESET_TOKEN_EXPIRE_MINUTES)
        session.add(
            PasswordResetToken(
                user_id=user.id,  # type: ignore[arg-type]
                token_hash=token_hash,
                expires_at=expires_at,
                is_used=False,
            )
        )
        session.commit()

        logger.info(
            "[DEV EMAIL SIMULATION] To: %s | Subject: RailConnect Password Reset | "
            "Reset Token (valid %d min): %s",
            user.email,
            settings.RESET_TOKEN_EXPIRE_MINUTES,
            raw_token,
        )
        if settings.DEBUG:
            dev_token = raw_token

    return ForgotPasswordResponse(
        message="If an account with that email exists, a password reset email has been sent.",
        simulated_email_sent=True,
        dev_reset_token=dev_token,
    )


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    payload: ResetPasswordRequest,
    session: Session = Depends(get_session),
) -> MessageResponse:
    """Reset a user's password using a single-use, non-expired reset token."""
    token_digest = hash_reset_token(payload.token)
    now = utcnow()

    with immediate_write_session(session):
        reset_record = session.exec(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == token_digest)
        ).first()

        if reset_record is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid password reset token.",
            )
        if reset_record.is_used:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Password reset token has already been used.",
            )
        if reset_record.expires_at <= now:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Password reset token has expired.",
            )

        # Atomic single-use claim to prevent race conditions
        claim_result = session.exec(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.id == reset_record.id,
                PasswordResetToken.is_used == False,  # noqa: E712
            )
            .values(is_used=True, used_at=now)
        )
        if claim_result.rowcount != 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Password reset token has already been used.",
            )

        user = session.get(User, reset_record.user_id)
        if user is None or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Associated user account is unavailable.",
            )

        user.hashed_password = hash_password(payload.new_password)
        session.add(user)

    return MessageResponse(message="Password has been reset successfully. You can now log in.")
