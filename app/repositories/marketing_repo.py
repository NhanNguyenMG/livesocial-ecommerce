"""Database repository for live reminders, marketing events, and referral tracking."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Coupon, LiveReminder, ReferralClick, User


def get_live_reminder(
    db: Session, session_id: int, email: str
) -> LiveReminder | None:
    stmt = select(LiveReminder).where(
        LiveReminder.live_session_id == session_id,
        LiveReminder.email == email,
    )
    return db.scalar(stmt)


def list_unnotified_reminders(db: Session, session_id: int) -> list[LiveReminder]:
    stmt = (
        select(LiveReminder)
        .where(
            LiveReminder.live_session_id == session_id,
            LiveReminder.is_notified.is_(False),
        )
        .order_by(LiveReminder.id.asc())
    )
    return list(db.scalars(stmt).all())


def get_coupon_by_code(db: Session, code: str) -> Coupon | None:
    return db.scalar(select(Coupon).where(Coupon.code == code))


def get_user_by_referral_code(db: Session, referral_code: str) -> User | None:
    return db.scalar(select(User).where(User.referral_code == referral_code))


def has_recent_referral_click(
    db: Session,
    *,
    referrer_user_id: int,
    visitor_ip: str,
    since: datetime,
) -> bool:
    stmt = (
        select(ReferralClick.id)
        .where(
            ReferralClick.referrer_user_id == referrer_user_id,
            ReferralClick.visitor_ip == visitor_ip,
            ReferralClick.created_at >= since,
        )
        .limit(1)
    )
    return db.scalar(stmt) is not None


def count_referral_clicks(
    db: Session, *, referrer_user_id: int, is_valid: bool
) -> int:
    stmt = select(func.count(ReferralClick.id)).where(
        ReferralClick.referrer_user_id == referrer_user_id,
        ReferralClick.is_valid.is_(is_valid),
    )
    return int(db.scalar(stmt) or 0)
