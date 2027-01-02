"""Database repository queries for the Admin Interactive BI Dashboard."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.models import (
    EventLog,
    LiveMetricPerMinute,
    LiveSession,
    Order,
    OrderItem,
    Payment,
    Product,
    SecurityAuditLog,
)

CONFIRMED_ORDER_STATUSES = ("CONFIRMED", "PROCESSING", "SHIPPING", "DELIVERED")


@dataclass(frozen=True)
class DashboardOrderFilter:
    """Normalized filter criteria applied across BI dashboard order queries."""

    date_from: datetime | None = None
    date_to: datetime | None = None
    category: str | None = None
    utm_source: str | None = None
    order_source: str | None = None
    province: str | None = None


def _build_utm_filter(column: ColumnElement[str | None], utm_source: str) -> ColumnElement[bool]:
    """Match exact utm_source while treating empty/NULL values as 'direct'."""
    if utm_source == "direct":
        return or_(
            column == "direct",
            column.is_(None),
            func.trim(column) == "",
        )
    return column == utm_source


def _build_order_conditions(filters: DashboardOrderFilter) -> list[ColumnElement[bool]]:
    """Build SQLAlchemy WHERE predicates for filtered Order queries without join fan-out."""
    conditions: list[ColumnElement[bool]] = []
    if filters.date_from is not None:
        conditions.append(Order.created_at >= filters.date_from)
    if filters.date_to is not None:
        conditions.append(Order.created_at <= filters.date_to)
    if filters.category is not None:
        # Filter via Order.id IN (...) so multi-item orders keep exact totals without fan-out.
        category_order_ids = (
            select(OrderItem.order_id)
            .join(Product, OrderItem.product_id == Product.id)
            .where(Product.category == filters.category)
        )
        conditions.append(Order.id.in_(category_order_ids))
    if filters.utm_source is not None:
        conditions.append(_build_utm_filter(Order.utm_source, filters.utm_source))
    if filters.order_source is not None:
        conditions.append(Order.order_source == filters.order_source)
    if filters.province is not None:
        conditions.append(Order.shipping_province == filters.province)
    return conditions


def get_order_overview_aggregates(
    db: Session, filters: DashboardOrderFilter
) -> dict[str, int]:
    """Compute core revenue and order count aggregates matching filters."""
    conditions = _build_order_conditions(filters)
    stmt = select(
        func.count(Order.id).label("total_orders"),
        func.coalesce(
            func.sum(case((Order.status != "CANCELLED", Order.total_amount), else_=0)),
            0,
        ).label("total_revenue"),
        func.coalesce(
            func.sum(case((Order.status != "CANCELLED", 1), else_=0)),
            0,
        ).label("non_cancelled_count"),
        func.coalesce(
            func.sum(case((Order.status == "DELIVERED", 1), else_=0)),
            0,
        ).label("delivered_orders"),
        func.coalesce(
            func.sum(case((Order.status.in_(CONFIRMED_ORDER_STATUSES), 1), else_=0)),
            0,
        ).label("confirmed_orders"),
        func.coalesce(
            func.sum(case((Order.status == "CANCELLED", 1), else_=0)),
            0,
        ).label("cancelled_orders"),
        func.coalesce(
            func.sum(case((Order.order_source == "LIVE", 1), else_=0)),
            0,
        ).label("live_orders"),
        func.coalesce(
            func.sum(case((Order.order_source == "WEB", 1), else_=0)),
            0,
        ).label("web_orders"),
        func.coalesce(
            func.sum(
                case(
                    (
                        and_(
                            Order.order_source == "LIVE",
                            Order.status.in_(CONFIRMED_ORDER_STATUSES),
                        ),
                        1,
                    ),
                    else_=0,
                )
            ),
            0,
        ).label("live_non_cancelled"),
    ).where(*conditions)

    row = db.execute(stmt).one()
    return {
        "total_orders": int(row.total_orders or 0),
        "total_revenue": int(row.total_revenue or 0),
        "non_cancelled_count": int(row.non_cancelled_count or 0),
        "delivered_orders": int(row.delivered_orders or 0),
        "confirmed_orders": int(row.confirmed_orders or 0),
        "cancelled_orders": int(row.cancelled_orders or 0),
        "live_orders": int(row.live_orders or 0),
        "web_orders": int(row.web_orders or 0),
        "live_non_cancelled": int(row.live_non_cancelled or 0),
    }


def get_peak_ccv(
    db: Session, *, date_from: datetime | None = None, date_to: datetime | None = None
) -> int:
    """Return maximum concurrent viewer count across recorded live minutes."""
    stmt = select(func.coalesce(func.max(LiveMetricPerMinute.ccv_count), 0))
    if date_from is not None:
        stmt = stmt.where(LiveMetricPerMinute.recorded_minute >= date_from)
    if date_to is not None:
        stmt = stmt.where(LiveMetricPerMinute.recorded_minute <= date_to)
    return int(db.scalar(stmt) or 0)


def get_security_alert_count(
    db: Session, *, date_from: datetime | None = None, date_to: datetime | None = None
) -> int:
    """Count security audit log entries within the optional UTC date range."""
    stmt = select(func.count(SecurityAuditLog.id))
    if date_from is not None:
        stmt = stmt.where(SecurityAuditLog.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(SecurityAuditLog.created_at <= date_to)
    return int(db.scalar(stmt) or 0)


def get_filter_options(db: Session) -> tuple[list[str], list[str]]:
    """Return distinct sorted UTM sources and shipping provinces present in the database."""
    order_utms = db.scalars(
        select(Order.utm_source)
        .where(Order.utm_source.is_not(None), func.trim(Order.utm_source) != "")
        .distinct()
    ).all()
    event_utms = db.scalars(
        select(EventLog.utm_source)
        .where(EventLog.utm_source.is_not(None), func.trim(EventLog.utm_source) != "")
        .distinct()
    ).all()
    utm_sources = sorted(
        {value.strip() for value in (*order_utms, *event_utms) if value and value.strip()}
    )

    province_rows = db.scalars(
        select(Order.shipping_province)
        .where(
            Order.shipping_province.is_not(None),
            func.trim(Order.shipping_province) != "",
        )
        .distinct()
    ).all()
    provinces = sorted(
        {value.strip() for value in province_rows if value and value.strip()}
    )
    return utm_sources, provinces


def list_live_sessions_ordered(db: Session) -> list[LiveSession]:
    """Return all livestream sessions ordered from newest scheduled_at to oldest."""
    stmt = select(LiveSession).order_by(
        LiveSession.scheduled_at.desc(), LiveSession.id.desc()
    )
    return list(db.scalars(stmt).all())


def get_session_ids_with_metrics(db: Session) -> set[int]:
    """Return IDs of livestream sessions that have recorded per-minute metrics."""
    rows = db.scalars(select(LiveMetricPerMinute.live_session_id).distinct()).all()
    return {int(session_id) for session_id in rows}


def get_live_session_metrics(
    db: Session, session_id: int
) -> list[LiveMetricPerMinute]:
    """Return per-minute metrics for a livestream session ordered ascending by time."""
    stmt = (
        select(LiveMetricPerMinute)
        .where(LiveMetricPerMinute.live_session_id == session_id)
        .order_by(LiveMetricPerMinute.recorded_minute.asc())
    )
    return list(db.scalars(stmt).all())


def get_event_counts_by_type(
    db: Session,
    *,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    utm_source: str | None = None,
) -> dict[str, int]:
    """Aggregate EventLog counts grouped by event_type for conversion funnel computation."""
    conditions: list[ColumnElement[bool]] = []
    if date_from is not None:
        conditions.append(EventLog.created_at >= date_from)
    if date_to is not None:
        conditions.append(EventLog.created_at <= date_to)
    if utm_source is not None:
        conditions.append(_build_utm_filter(EventLog.utm_source, utm_source))

    stmt = (
        select(EventLog.event_type, func.count(EventLog.id).label("cnt"))
        .where(*conditions)
        .group_by(EventLog.event_type)
    )
    return {str(row.event_type): int(row.cnt or 0) for row in db.execute(stmt).all()}


def count_non_cancelled_orders(
    db: Session,
    *,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    utm_source: str | None = None,
) -> int:
    """Count non-cancelled orders matching date and UTM filters."""
    conditions = _build_order_conditions(
        DashboardOrderFilter(
            date_from=date_from,
            date_to=date_to,
            utm_source=utm_source,
        )
    )
    stmt = select(func.count(Order.id)).where(*conditions, Order.status != "CANCELLED")
    return int(db.scalar(stmt) or 0)


def get_conversion_summary_and_trends(
    db: Session, filters: DashboardOrderFilter
) -> tuple[dict[str, int], list[tuple[str, int]], list[tuple[str, int, int]]]:
    """Fetch order conversion summary, top cancel reasons, and monthly trend rows."""
    conditions = _build_order_conditions(filters)

    summary_stmt = select(
        func.count(Order.id).label("total_count"),
        func.coalesce(
            func.sum(case((Order.status.in_(CONFIRMED_ORDER_STATUSES), 1), else_=0)), 0
        ).label("success_count"),
        func.coalesce(
            func.sum(case((Order.status == "CANCELLED", 1), else_=0)), 0
        ).label("cancelled_count"),
        func.coalesce(
            func.sum(case((Order.status == "PENDING", 1), else_=0)), 0
        ).label("pending_count"),
    ).where(*conditions)
    summary_row = db.execute(summary_stmt).one()
    summary = {
        "total_count": int(summary_row.total_count or 0),
        "success_count": int(summary_row.success_count or 0),
        "cancelled_count": int(summary_row.cancelled_count or 0),
        "pending_count": int(summary_row.pending_count or 0),
    }

    reason_expr = func.coalesce(
        func.nullif(func.trim(Order.cancel_reason), ""),
        "Lý do khác",
    )
    reasons_stmt = (
        select(reason_expr.label("reason"), func.count(Order.id).label("cnt"))
        .where(*conditions, Order.status == "CANCELLED")
        .group_by(reason_expr)
        .order_by(func.count(Order.id).desc(), reason_expr.asc())
        .limit(8)
    )
    reasons = [
        (str(row.reason), int(row.cnt or 0)) for row in db.execute(reasons_stmt).all()
    ]

    month_expr = func.to_char(
        Order.created_at.op("AT TIME ZONE")("UTC"),
        "YYYY-MM",
    )
    trend_stmt = (
        select(
            month_expr.label("month"),
            func.coalesce(
                func.sum(case((Order.status.in_(CONFIRMED_ORDER_STATUSES), 1), else_=0)),
                0,
            ).label("success_count"),
            func.coalesce(
                func.sum(case((Order.status == "CANCELLED", 1), else_=0)), 0
            ).label("cancelled_count"),
        )
        .where(*conditions)
        .group_by(month_expr)
        .order_by(month_expr.asc())
    )
    monthly_trend = [
        (str(row.month), int(row.success_count or 0), int(row.cancelled_count or 0))
        for row in db.execute(trend_stmt).all()
    ]
    return summary, reasons, monthly_trend


def get_utm_channel_metrics(
    db: Session, filters: DashboardOrderFilter
) -> list[tuple[str, int, int]]:
    """Aggregate order volume and non-cancelled revenue grouped by UTM source."""
    conditions = _build_order_conditions(filters)
    utm_expr = func.coalesce(func.nullif(func.trim(Order.utm_source), ""), "direct")
    revenue_expr = func.coalesce(
        func.sum(case((Order.status != "CANCELLED", Order.total_amount), else_=0)),
        0,
    )
    stmt = (
        select(
            utm_expr.label("utm_source"),
            func.count(Order.id).label("orders"),
            revenue_expr.label("revenue"),
        )
        .where(*conditions)
        .group_by(utm_expr)
        .order_by(revenue_expr.desc(), func.count(Order.id).desc(), utm_expr.asc())
    )
    return [
        (str(row.utm_source), int(row.orders or 0), int(row.revenue or 0))
        for row in db.execute(stmt).all()
    ]


def get_province_metrics(
    db: Session, filters: DashboardOrderFilter
) -> list[tuple[str, int, int]]:
    """Aggregate order volume and non-cancelled revenue grouped by shipping province."""
    conditions = _build_order_conditions(filters)
    revenue_expr = func.coalesce(
        func.sum(case((Order.status != "CANCELLED", Order.total_amount), else_=0)),
        0,
    )
    stmt = (
        select(
            Order.shipping_province.label("province"),
            func.count(Order.id).label("orders"),
            revenue_expr.label("revenue"),
        )
        .where(*conditions)
        .group_by(Order.shipping_province)
        .order_by(
            revenue_expr.desc(),
            func.count(Order.id).desc(),
            Order.shipping_province.asc(),
        )
    )
    return [
        (str(row.province), int(row.orders or 0), int(row.revenue or 0))
        for row in db.execute(stmt).all()
    ]


def _security_date_conditions(
    date_from: datetime | None, date_to: datetime | None
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if date_from is not None:
        conditions.append(SecurityAuditLog.created_at >= date_from)
    if date_to is not None:
        conditions.append(SecurityAuditLog.created_at <= date_to)
    return conditions


def get_security_category_counts(
    db: Session, *, date_from: datetime | None = None, date_to: datetime | None = None
) -> list[tuple[str, int]]:
    """Return security audit alert counts grouped by event_category descending."""
    conditions = _security_date_conditions(date_from, date_to)
    stmt = (
        select(
            SecurityAuditLog.event_category,
            func.count(SecurityAuditLog.id).label("cnt"),
        )
        .where(*conditions)
        .group_by(SecurityAuditLog.event_category)
        .order_by(func.count(SecurityAuditLog.id).desc(), SecurityAuditLog.event_category.asc())
    )
    return [
        (str(row.event_category), int(row.cnt or 0)) for row in db.execute(stmt).all()
    ]


def get_payment_failure_stats(
    db: Session, *, date_from: datetime | None = None, date_to: datetime | None = None
) -> tuple[int, int]:
    """Return (failed_payment_count, total_payment_count) within optional date bounds."""
    conditions: list[ColumnElement[bool]] = []
    if date_from is not None:
        conditions.append(Payment.created_at >= date_from)
    if date_to is not None:
        conditions.append(Payment.created_at <= date_to)

    stmt = select(
        func.coalesce(
            func.sum(
                case(
                    (or_(Payment.status == "FAILED", Payment.checksum_valid.is_(False)), 1),
                    else_=0,
                )
            ),
            0,
        ).label("failed_count"),
        func.count(Payment.id).label("total_count"),
    ).where(*conditions)
    row = db.execute(stmt).one()
    return int(row.failed_count or 0), int(row.total_count or 0)


def get_security_daily_trend(
    db: Session, *, date_from: datetime | None = None, date_to: datetime | None = None
) -> list[tuple[str, int]]:
    """Return daily count of security audit events sorted ascending by YYYY-MM-DD."""
    conditions = _security_date_conditions(date_from, date_to)
    day_expr = func.to_char(
        SecurityAuditLog.created_at.op("AT TIME ZONE")("UTC"),
        "YYYY-MM-DD",
    )
    stmt = (
        select(day_expr.label("day"), func.count(SecurityAuditLog.id).label("cnt"))
        .where(*conditions)
        .group_by(day_expr)
        .order_by(day_expr.asc())
    )
    return [(str(row.day), int(row.cnt or 0)) for row in db.execute(stmt).all()]


def get_top_suspicious_ips(
    db: Session,
    *,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 8,
) -> list[tuple[str, int]]:
    """Return top source IP addresses ranked by security audit alert count."""
    conditions = _security_date_conditions(date_from, date_to)
    stmt = (
        select(
            SecurityAuditLog.ip_address,
            func.count(SecurityAuditLog.id).label("cnt"),
        )
        .where(*conditions)
        .group_by(SecurityAuditLog.ip_address)
        .order_by(func.count(SecurityAuditLog.id).desc(), SecurityAuditLog.ip_address.asc())
        .limit(limit)
    )
    return [
        (str(row.ip_address), int(row.cnt or 0)) for row in db.execute(stmt).all()
    ]


def get_recent_security_logs(
    db: Session,
    *,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 20,
) -> list[SecurityAuditLog]:
    """Return most recent security audit logs matching optional date bounds."""
    conditions = _security_date_conditions(date_from, date_to)
    stmt = (
        select(SecurityAuditLog)
        .where(*conditions)
        .order_by(SecurityAuditLog.created_at.desc(), SecurityAuditLog.id.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).all())


def get_drilldown_orders(
    db: Session, filters: DashboardOrderFilter, *, limit: int = 30
) -> tuple[int, list[Order]]:
    """Return total count and most recent matching orders with eager-loaded items."""
    conditions = _build_order_conditions(filters)
    total_matching = int(
        db.scalar(select(func.count(Order.id)).where(*conditions)) or 0
    )
    stmt = (
        select(Order)
        .options(selectinload(Order.items))
        .where(*conditions)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .limit(limit)
    )
    orders = list(db.scalars(stmt).all())
    return total_matching, orders
