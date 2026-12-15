"""Marketing business logic: live reminders, event logs, and anti-fraud referrals."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Coupon,
    EventLog,
    LiveReminder,
    LiveSession,
    ReferralClick,
    SecurityAuditLog,
    User,
)
from app.schemas.marketing import EventLogCreate, LiveReminderCreate, ReferralStatusOut

REFERRAL_TARGET_CLICKS = 3
REFERRAL_REWARD_DISCOUNT = Decimal("100000")
REFERRAL_MIN_ORDER_AMOUNT = Decimal("500000")
REFERRAL_REWARD_DAYS = 30
DUPLICATE_IP_WINDOW_HOURS = 24


def _clean_optional(value: str | None, max_len: int) -> str | None:
    """Trim optional string inputs and return None when empty."""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned[:max_len] if cleaned else None


def register_live_reminder(
    db: Session,
    *,
    session_id: int,
    payload: LiveReminderCreate,
    user: User | None,
) -> LiveReminder:
    """Idempotently register or update an email reminder for a live session."""
    live_session = db.scalar(select(LiveSession).where(LiveSession.id == session_id))
    if live_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Live session not found",
        )

    normalized_email = str(payload.email).strip().lower()[:150]
    utm_source = _clean_optional(payload.utm_source, 80)
    utm_campaign = _clean_optional(payload.utm_campaign, 120)

    existing = db.scalar(
        select(LiveReminder).where(
            LiveReminder.live_session_id == session_id,
            LiveReminder.email == normalized_email,
        )
    )
    if existing is not None:
        if utm_source is not None:
            existing.utm_source = utm_source
        if utm_campaign is not None:
            existing.utm_campaign = utm_campaign
        if user is not None and existing.user_id is None:
            existing.user_id = user.id
        db.commit()
        db.refresh(existing)
        return existing

    reminder = LiveReminder(
        live_session_id=session_id,
        email=normalized_email,
        user_id=user.id if user is not None else None,
        utm_source=utm_source,
        utm_campaign=utm_campaign,
    )
    db.add(reminder)
    db.commit()
    db.refresh(reminder)
    return reminder


def record_event(
    db: Session,
    *,
    payload: EventLogCreate,
    user: User | None,
    client_ip: str,
) -> EventLog:
    """Persist a user journey tracking event for BI funnel and UTM attribution."""
    event = EventLog(
        session_id=payload.session_id.strip()[:64],
        user_id=user.id if user is not None else None,
        event_type=payload.event_type,
        target_id=_clean_optional(payload.target_id, 80),
        utm_source=_clean_optional(payload.utm_source, 80),
        utm_medium=_clean_optional(payload.utm_medium, 80),
        utm_campaign=_clean_optional(payload.utm_campaign, 120),
        device_type=payload.device_type,
        ip_address=_clean_optional(client_ip, 45),
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def _ensure_referral_reward_coupon(db: Session, referrer_id: int) -> str:
    """Ensure the 100k VND referral reward coupon exists once threshold is reached."""
    reward_code = f"REF100K-{referrer_id}"
    existing_coupon = db.scalar(select(Coupon).where(Coupon.code == reward_code))
    if existing_coupon is None:
        now = datetime.now(timezone.utc)
        db.add(
            Coupon(
                code=reward_code,
                discount_type="FIXED_AMOUNT",
                discount_value=REFERRAL_REWARD_DISCOUNT,
                min_order_amount=REFERRAL_MIN_ORDER_AMOUNT,
                start_at=now,
                end_at=now + timedelta(days=REFERRAL_REWARD_DAYS),
                usage_limit=1,
                used_count=0,
                is_active=True,
                voucher_type="REFERRAL",
            )
        )
    return reward_code


def process_referral_click(
    db: Session,
    *,
    referral_code: str,
    live_session_id: int | None,
    visitor_ip: str,
    user_agent: str | None,
    current_user: User | None,
) -> dict[str, Any]:
    """Validate a referral click, audit fraud attempts, and award 100k coupon at 3 clicks."""
    normalized_code = referral_code.strip().upper()
    referrer = db.scalar(select(User).where(User.referral_code == normalized_code))
    if referrer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Referral code not found",
        )

    normalized_ip = (visitor_ip or "127.0.0.1").strip()[:45] or "127.0.0.1"

    resolved_session_id: int | None = None
    if live_session_id is not None:
        resolved_session_id = db.scalar(
            select(LiveSession.id).where(LiveSession.id == live_session_id)
        )

    is_valid = True
    invalid_reason: str | None = None

    if current_user is not None and current_user.id == referrer.id:
        is_valid = False
        invalid_reason = "SELF_REFERRAL"
    else:
        window_start = datetime.now(timezone.utc) - timedelta(
            hours=DUPLICATE_IP_WINDOW_HOURS
        )
        duplicate_click = db.scalar(
            select(ReferralClick.id)
            .where(
                ReferralClick.referrer_user_id == referrer.id,
                ReferralClick.visitor_ip == normalized_ip,
                ReferralClick.created_at >= window_start,
            )
            .limit(1)
        )
        if duplicate_click is not None:
            is_valid = False
            invalid_reason = "DUPLICATE_IP_24H"

    click = ReferralClick(
        referrer_user_id=referrer.id,
        live_session_id=resolved_session_id,
        visitor_ip=normalized_ip,
        user_agent=(user_agent or "")[:300] or None,
        is_valid=is_valid,
        invalid_reason=invalid_reason,
    )
    db.add(click)

    if not is_valid:
        db.add(
            SecurityAuditLog(
                user_id=referrer.id,
                ip_address=normalized_ip,
                event_category="INVALID_REFERRAL_CLICK",
                severity="MEDIUM",
                details={
                    "referral_code": normalized_code,
                    "invalid_reason": invalid_reason,
                },
            )
        )

    # Flush explicitly because SessionLocal uses autoflush=False.
    db.flush()

    reward_coupon_code: str | None = None
    if is_valid:
        valid_count = (
            db.scalar(
                select(func.count(ReferralClick.id)).where(
                    ReferralClick.referrer_user_id == referrer.id,
                    ReferralClick.is_valid.is_(True),
                )
            )
            or 0
        )
        if valid_count >= REFERRAL_TARGET_CLICKS:
            reward_coupon_code = _ensure_referral_reward_coupon(db, referrer.id)

    db.commit()
    return {
        "referrer": referrer,
        "is_valid": is_valid,
        "invalid_reason": invalid_reason,
        "reward_coupon_code": reward_coupon_code,
    }


def get_referral_status(
    db: Session,
    user: User,
    base_url: str,
    live_session_id: int | None = None,
) -> ReferralStatusOut:
    """Return referral click counters, share URL, and unlocked reward coupon code."""
    valid_clicks = (
        db.scalar(
            select(func.count(ReferralClick.id)).where(
                ReferralClick.referrer_user_id == user.id,
                ReferralClick.is_valid.is_(True),
            )
        )
        or 0
    )
    invalid_clicks = (
        db.scalar(
            select(func.count(ReferralClick.id)).where(
                ReferralClick.referrer_user_id == user.id,
                ReferralClick.is_valid.is_(False),
            )
        )
        or 0
    )

    reward_code = f"REF100K-{user.id}"
    reward_coupon = db.scalar(select(Coupon).where(Coupon.code == reward_code))

    share_url = f"{base_url.rstrip('/')}/r/{user.referral_code}"
    if live_session_id is not None:
        share_url = f"{share_url}?session_id={live_session_id}"

    return ReferralStatusOut(
        referral_code=user.referral_code,
        share_url=share_url,
        valid_clicks=valid_clicks,
        invalid_clicks=invalid_clicks,
        target_clicks=REFERRAL_TARGET_CLICKS,
        reward_coupon_code=reward_coupon.code if reward_coupon is not None else None,
    )
