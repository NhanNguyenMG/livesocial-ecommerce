"""Database repository for livestream sessions, products, comments, metrics, and flash vouchers."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import (
    Coupon,
    LiveComment,
    LiveMetricPerMinute,
    LiveSession,
    LiveSessionProduct,
    Order,
    Product,
)


def list_live_sessions(db: Session) -> list[LiveSession]:
    stmt = select(LiveSession).order_by(LiveSession.scheduled_at.desc())
    return list(db.scalars(stmt).all())


def get_upcoming_session(db: Session) -> LiveSession | None:
    stmt = (
        select(LiveSession)
        .where(LiveSession.status.in_(["LIVE", "SCHEDULED"]))
        .order_by(LiveSession.scheduled_at.asc())
        .limit(1)
    )
    return db.scalar(stmt)


def list_session_slugs(db: Session) -> list[str]:
    stmt = select(LiveSession.slug).order_by(LiveSession.id.asc())
    return list(db.scalars(stmt).all())


def get_session_by_id(db: Session, session_id: int) -> LiveSession | None:
    return db.scalar(select(LiveSession).where(LiveSession.id == session_id))


def get_session_by_slug(db: Session, slug: str) -> LiveSession | None:
    return db.scalar(select(LiveSession).where(LiveSession.slug == slug))


def get_session_products_with_details(
    db: Session, session_id: int
) -> list[tuple[LiveSessionProduct, Product]]:
    stmt = (
        select(LiveSessionProduct, Product)
        .join(Product, LiveSessionProduct.product_id == Product.id)
        .options(selectinload(Product.images))
        .where(LiveSessionProduct.live_session_id == session_id)
        .order_by(LiveSessionProduct.sort_order.asc(), LiveSessionProduct.id.asc())
    )
    return list(db.execute(stmt).all())


def get_recent_comments(
    db: Session, session_id: int, limit: int = 40
) -> list[tuple[LiveComment, str]]:
    from app.models import User

    stmt = (
        select(LiveComment, User.full_name)
        .join(User, LiveComment.user_id == User.id)
        .where(
            LiveComment.live_session_id == session_id,
            LiveComment.is_flagged_spam.is_(False),
        )
        .order_by(LiveComment.created_at.desc())
        .limit(limit)
    )
    rows = list(db.execute(stmt).all())
    rows.reverse()
    return [(row[0], row[1]) for row in rows]


def get_active_flash_voucher(db: Session, session_id: int) -> Coupon | None:
    now = datetime.now(timezone.utc)
    stmt = (
        select(Coupon)
        .where(
            Coupon.live_session_id == session_id,
            Coupon.voucher_type == "FLASH_LIVE",
            Coupon.is_active.is_(True),
            Coupon.start_at <= now,
            Coupon.end_at > now,
        )
        .order_by(Coupon.start_at.desc(), Coupon.id.desc())
        .limit(1)
    )
    return db.scalar(stmt)


def lock_product_by_live_code(db: Session, live_code: str) -> Product | None:
    stmt = (
        select(Product)
        .where(Product.live_code == live_code.strip().upper())
        .with_for_update()
    )
    return db.scalar(stmt)


def lock_session_product(
    db: Session, session_id: int, product_id: int
) -> LiveSessionProduct | None:
    stmt = (
        select(LiveSessionProduct)
        .where(
            LiveSessionProduct.live_session_id == session_id,
            LiveSessionProduct.product_id == product_id,
        )
        .with_for_update()
    )
    return db.scalar(stmt)


def upsert_minute_metric(
    db: Session,
    *,
    session_id: int,
    ccv_count: int,
    comment_delta: int = 0,
    order_delta: int = 0,
    revenue_delta: Decimal = Decimal("0"),
    now: datetime | None = None,
) -> LiveMetricPerMinute:
    ts = (now or datetime.now(timezone.utc)).replace(second=0, microsecond=0)
    metric = db.scalar(
        select(LiveMetricPerMinute)
        .where(
            LiveMetricPerMinute.live_session_id == session_id,
            LiveMetricPerMinute.recorded_minute == ts,
        )
        .with_for_update()
    )
    if metric is None:
        metric = LiveMetricPerMinute(
            live_session_id=session_id,
            recorded_minute=ts,
            ccv_count=max(0, ccv_count),
            comment_count=max(0, comment_delta),
            order_count=max(0, order_delta),
            revenue_amount=max(Decimal("0"), revenue_delta),
        )
        db.add(metric)
    else:
        metric.ccv_count = max(metric.ccv_count, ccv_count)
        metric.comment_count += comment_delta
        metric.order_count += order_delta
        metric.revenue_amount += revenue_delta
    return metric


def list_live_session_orders(
    db: Session, session_id: int, limit: int = 30
) -> list[Order]:
    stmt = (
        select(Order)
        .options(selectinload(Order.items), joinedload(Order.payment))
        .where(Order.live_session_id == session_id)
        .order_by(Order.created_at.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).all())
