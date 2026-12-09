"""Database repository for users, addresses, and security audit logs."""

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Address, SecurityAuditLog, User


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def get_user_by_id(db: Session, user_id: int) -> User | None:
    return db.scalar(select(User).where(User.id == user_id))


def create_user(
    db: Session,
    *,
    full_name: str,
    email: str,
    password_hash: str,
    phone: str | None,
    referral_code: str,
    role: str = "CUSTOMER",
) -> User:
    user = User(
        full_name=full_name.strip(),
        email=email.strip().lower(),
        password_hash=password_hash,
        phone=phone.strip() if phone else None,
        role=role,
        referral_code=referral_code,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def log_security_event(
    db: Session,
    *,
    ip_address: str,
    event_category: str,
    severity: str = "LOW",
    user_id: int | None = None,
    details: dict[str, Any] | None = None,
) -> SecurityAuditLog:
    entry = SecurityAuditLog(
        user_id=user_id,
        ip_address=ip_address,
        event_category=event_category,
        severity=severity,
        details=details or {},
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def list_user_addresses(db: Session, user_id: int) -> list[Address]:
    stmt = (
        select(Address)
        .where(Address.user_id == user_id)
        .order_by(Address.is_default.desc(), Address.id.desc())
    )
    return list(db.scalars(stmt).all())


def create_user_address(
    db: Session, *, user_id: int, data: dict[str, Any]
) -> Address:
    if data.get("is_default"):
        db.execute(
            update(Address)
            .where(Address.user_id == user_id, Address.is_default.is_(True))
            .values(is_default=False)
        )
    address = Address(user_id=user_id, **data)
    db.add(address)
    db.commit()
    db.refresh(address)
    return address
