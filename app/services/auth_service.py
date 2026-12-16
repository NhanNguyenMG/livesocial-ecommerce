"""Authentication, lockout enforcement, and address business logic."""

from datetime import datetime, timedelta, timezone
import secrets

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.models import Address, User
from app.repositories import user_repo
from app.schemas.auth import AddressCreate, LoginRequest, RegisterRequest

MAX_FAILED_LOGIN_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


def _generate_referral_code() -> str:
    return f"REF-{secrets.token_hex(4).upper()}"


def register_user(db: Session, payload: RegisterRequest) -> User:
    normalized_email = payload.email.strip().lower()
    if user_repo.get_user_by_email(db, normalized_email) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email address is already registered",
        )
    return user_repo.create_user(
        db,
        full_name=payload.full_name,
        email=normalized_email,
        password_hash=hash_password(payload.password),
        phone=payload.phone,
        referral_code=_generate_referral_code(),
    )


def authenticate_user(
    db: Session, payload: LoginRequest, client_ip: str
) -> tuple[User, str]:
    normalized_email = payload.email.strip().lower()
    user = user_repo.get_user_by_email(db, normalized_email)
    now = datetime.now(timezone.utc)

    if user is None:
        user_repo.log_security_event(
            db,
            ip_address=client_ip,
            event_category="LOGIN_FAILED",
            severity="LOW",
            details={"email": normalized_email, "reason": "unknown_email"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if user.status == "LOCKED":
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account has been administratively locked",
        )

    if user.locked_until is not None and user.locked_until > now:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account is temporarily locked due to too many failed login attempts",
        )

    # Clear expired temporary lockout before verifying credentials
    if user.locked_until is not None and user.locked_until <= now:
        user.locked_until = None
        user.failed_login_count = 0

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_count += 1
        if user.failed_login_count >= MAX_FAILED_LOGIN_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            db.commit()
            user_repo.log_security_event(
                db,
                user_id=user.id,
                ip_address=client_ip,
                event_category="ACCOUNT_LOCKED",
                severity="HIGH",
                details={
                    "email": normalized_email,
                    "failed_login_count": user.failed_login_count,
                    "locked_until": user.locked_until.isoformat(),
                },
            )
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="Account locked for 15 minutes after 5 failed login attempts",
            )

        db.commit()
        user_repo.log_security_event(
            db,
            user_id=user.id,
            ip_address=client_ip,
            event_category="LOGIN_FAILED",
            severity="LOW",
            details={
                "email": normalized_email,
                "failed_login_count": user.failed_login_count,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    user.failed_login_count = 0
    user.locked_until = None
    db.commit()
    db.refresh(user)

    token = create_access_token(user_id=user.id, role=user.role)
    return user, token


def list_addresses(db: Session, user: User) -> list[Address]:
    return user_repo.list_user_addresses(db, user.id)


def create_address(db: Session, user: User, payload: AddressCreate) -> Address:
    return user_repo.create_user_address(
        db, user_id=user.id, data=payload.model_dump()
    )


def get_active_user_by_id(db: Session, user_id: int) -> User | None:
    """Return an ACTIVE user by ID for session/WebSocket resolution."""
    user = user_repo.get_user_by_id(db, user_id)
    if user is None or user.status != "ACTIVE":
        return None
    return user


def resolve_valid_referrer_id(
    db: Session, raw_ref: str | None, buyer_id: int
) -> int | None:
    """Validate referrer cookie value against existing non-self users."""
    if not raw_ref or not raw_ref.isdigit():
        return None
    ref_id = int(raw_ref)
    if ref_id == buyer_id:
        return None
    return ref_id if user_repo.get_user_by_id(db, ref_id) is not None else None
