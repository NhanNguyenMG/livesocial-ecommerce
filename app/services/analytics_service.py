"""Business logic for Admin Interactive BI Dashboard metrics and cross-filtering."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.repositories import analytics_repo
from app.repositories.analytics_repo import DashboardOrderFilter
from app.schemas.dashboard import (
    CancelReasonOut,
    DashboardOverviewOut,
    DrilldownOrderOut,
    DrilldownOut,
    FilterOptionsOut,
    FunnelOut,
    FunnelStageOut,
    LiveConversionOut,
    LiveConversionSummaryOut,
    LiveSessionOptionOut,
    LiveTimelineOut,
    LiveTimelinePointOut,
    MonthlyConversionOut,
    ProvinceMetricOut,
    SecurityCategoryOut,
    SecurityDailyTrendOut,
    SecurityLogItemOut,
    SecurityMonitorOut,
    SecuritySummaryOut,
    SuspiciousIpOut,
    TrafficGeoOut,
    UtmChannelOut,
)

PRODUCT_CATEGORIES = ["SMARTPHONE", "TABLET", "EARPHONE", "CHARGER", "CABLE"]
VN_TIMEZONE = timezone(timedelta(hours=7))


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def parse_date_bound(raw: str | None, *, end_of_day: bool = False) -> datetime | None:
    """Parse an optional YYYY-MM-DD date string into a UTC start or end-of-day datetime."""
    cleaned = _clean_text(raw)
    if cleaned is None:
        return None
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid date '{cleaned}'. Expected YYYY-MM-DD.",
        ) from exc

    if end_of_day:
        return datetime(
            parsed.year,
            parsed.month,
            parsed.day,
            23,
            59,
            59,
            999999,
            tzinfo=timezone.utc,
        )
    return datetime(parsed.year, parsed.month, parsed.day, 0, 0, 0, tzinfo=timezone.utc)


def build_order_filters(
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    category: str | None = None,
    utm_source: str | None = None,
    order_source: str | None = None,
    province: str | None = None,
) -> DashboardOrderFilter:
    """Normalize dashboard query parameters into a canonical filter object."""
    parsed_from = parse_date_bound(date_from, end_of_day=False)
    parsed_to = parse_date_bound(date_to, end_of_day=True)

    normalized_category = _clean_text(category)
    if normalized_category is not None:
        normalized_category = normalized_category.upper()
        if normalized_category == "ALL":
            normalized_category = None

    normalized_source = _clean_text(order_source)
    if normalized_source is not None:
        normalized_source = normalized_source.upper()
        if normalized_source == "ALL":
            normalized_source = None
        elif normalized_source not in ("WEB", "LIVE"):
            raise HTTPException(
                status_code=422,
                detail="order_source must be ALL, WEB, or LIVE.",
            )

    return DashboardOrderFilter(
        date_from=parsed_from,
        date_to=parsed_to,
        category=normalized_category,
        utm_source=_clean_text(utm_source),
        order_source=normalized_source,
        province=_clean_text(province),
    )


def get_overview(
    db: Session,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    category: str | None = None,
    utm_source: str | None = None,
    order_source: str | None = None,
    province: str | None = None,
) -> DashboardOverviewOut:
    """Return KPI summary cards and available global filter options."""
    filters = build_order_filters(
        date_from=date_from,
        date_to=date_to,
        category=category,
        utm_source=utm_source,
        order_source=order_source,
        province=province,
    )
    agg = analytics_repo.get_order_overview_aggregates(db, filters)
    peak_ccv = analytics_repo.get_peak_ccv(
        db, date_from=filters.date_from, date_to=filters.date_to
    )
    security_alert_count = analytics_repo.get_security_alert_count(
        db, date_from=filters.date_from, date_to=filters.date_to
    )
    utm_sources, provinces = analytics_repo.get_filter_options(db)

    total_revenue = agg["total_revenue"]
    non_cancelled = agg["non_cancelled_count"]
    live_orders = agg["live_orders"]
    live_non_cancelled = agg["live_non_cancelled"]

    avg_order_value = total_revenue // max(1, non_cancelled)
    live_success_rate = (
        round(live_non_cancelled / live_orders * 100, 1) if live_orders > 0 else 0.0
    )

    return DashboardOverviewOut(
        total_revenue=total_revenue,
        total_orders=agg["total_orders"],
        delivered_orders=agg["delivered_orders"],
        confirmed_orders=agg["confirmed_orders"],
        cancelled_orders=agg["cancelled_orders"],
        live_orders=live_orders,
        web_orders=agg["web_orders"],
        avg_order_value=avg_order_value,
        live_success_rate=live_success_rate,
        peak_ccv=peak_ccv,
        security_alert_count=security_alert_count,
        filter_options=FilterOptionsOut(
            categories=list(PRODUCT_CATEGORIES),
            utm_sources=utm_sources,
            provinces=provinces,
        ),
    )


def get_live_timeline(
    db: Session, *, session_id: int | None = None
) -> LiveTimelineOut:
    """Return per-minute CCV, comment speed, and revenue timeline for a live session."""
    sessions = analytics_repo.list_live_sessions_ordered(db)
    session_options = [
        LiveSessionOptionOut(
            id=s.id, title=s.title, slug=s.slug, status=s.status
        )
        for s in sessions
    ]

    selected_model = None
    if session_id is not None:
        selected_model = next((s for s in sessions if s.id == session_id), None)
    elif sessions:
        selected_model = next((s for s in sessions if s.status == "LIVE"), None)
        if selected_model is None:
            with_metrics = analytics_repo.get_session_ids_with_metrics(db)
            selected_model = next(
                (s for s in sessions if s.id in with_metrics), sessions[0]
            )

    points: list[LiveTimelinePointOut] = []
    if selected_model is not None:
        metrics = analytics_repo.get_live_session_metrics(db, selected_model.id)
        for m in metrics:
            recorded = m.recorded_minute
            if recorded.tzinfo is None:
                recorded = recorded.replace(tzinfo=timezone.utc)
            minute_label = recorded.astimezone(VN_TIMEZONE).strftime("%H:%M")
            points.append(
                LiveTimelinePointOut(
                    minute_label=minute_label,
                    recorded_minute=recorded,
                    ccv_count=int(m.ccv_count or 0),
                    comment_count=int(m.comment_count or 0),
                    order_count=int(m.order_count or 0),
                    revenue_amount=int(m.revenue_amount or 0),
                )
            )

    selected_out = (
        LiveSessionOptionOut(
            id=selected_model.id,
            title=selected_model.title,
            slug=selected_model.slug,
            status=selected_model.status,
        )
        if selected_model is not None
        else None
    )
    return LiveTimelineOut(
        selected_session=selected_out,
        sessions=session_options,
        points=points,
    )


def get_funnel(
    db: Session,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    utm_source: str | None = None,
) -> FunnelOut:
    """Compute the 4-stage customer conversion funnel from EventLog behavioral events."""
    parsed_from = parse_date_bound(date_from, end_of_day=False)
    parsed_to = parse_date_bound(date_to, end_of_day=True)
    cleaned_utm = _clean_text(utm_source)

    counts = analytics_repo.get_event_counts_by_type(
        db, date_from=parsed_from, date_to=parsed_to, utm_source=cleaned_utm
    )
    visit_count = counts.get("page_view", 0) + counts.get("join_live", 0)
    engage_count = counts.get("product_view", 0) + counts.get("comment_order", 0)
    intent_count = counts.get("add_to_cart", 0) + counts.get("begin_checkout", 0)
    purchase_count = counts.get("purchase", 0)

    # Fall back to non-cancelled orders when behavioral purchase logs have not been recorded.
    if sum(counts.values()) == 0 or purchase_count == 0:
        fallback_orders = analytics_repo.count_non_cancelled_orders(
            db, date_from=parsed_from, date_to=parsed_to, utm_source=cleaned_utm
        )
        if fallback_orders > purchase_count:
            purchase_count = fallback_orders

    raw_stages = [
        ("visit", "Tiếp cận (Web / Phòng Live)", visit_count),
        ("engage", "Xem SP / Bình luận #MUA", engage_count),
        ("intent", "Giỏ hàng & Checkout", intent_count),
        ("purchase", "Thanh toán Thành công", purchase_count),
    ]

    top_count = raw_stages[0][2]
    stages: list[FunnelStageOut] = []
    for idx, (stage_key, label, count) in enumerate(raw_stages):
        if idx == 0:
            rate = 100.0 if count > 0 else 0.0
        else:
            rate = round(count / top_count * 100, 1) if top_count > 0 else 0.0
        stages.append(
            FunnelStageOut(
                stage=stage_key,
                label=label,
                count=count,
                conversion_rate=rate,
            )
        )
    return FunnelOut(stages=stages)


def get_live_conversion(
    db: Session,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    category: str | None = None,
    utm_source: str | None = None,
    order_source: str | None = None,
    province: str | None = None,
) -> LiveConversionOut:
    """Compute post-live conversion vs cancellation breakdown, reasons, and monthly trend."""
    filters = build_order_filters(
        date_from=date_from,
        date_to=date_to,
        category=category,
        utm_source=utm_source,
        order_source=order_source,
        province=province,
    )
    # Focus on LIVE orders by default unless user explicitly filters to WEB.
    effective_source = "WEB" if filters.order_source == "WEB" else "LIVE"
    scoped_filters = replace(filters, order_source=effective_source)

    raw_summary, raw_reasons, raw_trend = analytics_repo.get_conversion_summary_and_trends(
        db, scoped_filters
    )
    total_count = raw_summary["total_count"]
    success_count = raw_summary["success_count"]
    cancelled_count = raw_summary["cancelled_count"]

    success_rate = (
        round(success_count / total_count * 100, 1) if total_count > 0 else 0.0
    )
    cancel_rate = (
        round(cancelled_count / total_count * 100, 1) if total_count > 0 else 0.0
    )

    return LiveConversionOut(
        summary=LiveConversionSummaryOut(
            success_count=success_count,
            cancelled_count=cancelled_count,
            pending_count=raw_summary["pending_count"],
            total_count=total_count,
            success_rate=success_rate,
            cancel_rate=cancel_rate,
        ),
        cancel_reasons=[
            CancelReasonOut(reason=reason, count=cnt) for reason, cnt in raw_reasons
        ],
        monthly_trend=[
            MonthlyConversionOut(
                month=month, success_count=succ, cancelled_count=canc
            )
            for month, succ, canc in raw_trend
        ],
    )


def get_traffic_geo(
    db: Session,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    category: str | None = None,
    utm_source: str | None = None,
    order_source: str | None = None,
    province: str | None = None,
) -> TrafficGeoOut:
    """Compute UTM channel revenue and provincial distribution with sibling cross-filtering."""
    filters = build_order_filters(
        date_from=date_from,
        date_to=date_to,
        category=category,
        utm_source=utm_source,
        order_source=order_source,
        province=province,
    )
    # Omit each chart's own dimension so sibling bars/provinces remain clickable.
    utm_rows = analytics_repo.get_utm_channel_metrics(
        db, replace(filters, utm_source=None)
    )
    province_rows = analytics_repo.get_province_metrics(
        db, replace(filters, province=None)
    )

    return TrafficGeoOut(
        utm_channels=[
            UtmChannelOut(utm_source=utm, orders=orders, revenue=revenue)
            for utm, orders, revenue in utm_rows
        ],
        provinces=[
            ProvinceMetricOut(province=prov, orders=orders, revenue=revenue)
            for prov, orders, revenue in province_rows
        ],
        selected_utm=filters.utm_source,
        selected_province=filters.province,
    )


def get_security_monitor(
    db: Session,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
) -> SecurityMonitorOut:
    """Aggregate operational security alerts, payment failure rate, IPs, and recent logs."""
    parsed_from = parse_date_bound(date_from, end_of_day=False)
    parsed_to = parse_date_bound(date_to, end_of_day=True)

    category_rows = analytics_repo.get_security_category_counts(
        db, date_from=parsed_from, date_to=parsed_to
    )
    counts_map = dict(category_rows)

    failed_payments, total_payments = analytics_repo.get_payment_failure_stats(
        db, date_from=parsed_from, date_to=parsed_to
    )
    payment_failure_rate = (
        round(failed_payments / total_payments * 100, 1) if total_payments > 0 else 0.0
    )

    daily_rows = analytics_repo.get_security_daily_trend(
        db, date_from=parsed_from, date_to=parsed_to
    )
    ip_rows = analytics_repo.get_top_suspicious_ips(
        db, date_from=parsed_from, date_to=parsed_to, limit=8
    )
    recent_models = analytics_repo.get_recent_security_logs(
        db, date_from=parsed_from, date_to=parsed_to, limit=20
    )

    total_alerts = sum(counts_map.values())
    return SecurityMonitorOut(
        summary=SecuritySummaryOut(
            payment_checksum_fail=counts_map.get("PAYMENT_CHECKSUM_FAIL", 0),
            login_anomalies=(
                counts_map.get("LOGIN_FAILED", 0) + counts_map.get("ACCOUNT_LOCKED", 0)
            ),
            suspicious_cancels=counts_map.get("SUSPICIOUS_CANCEL", 0),
            spam_and_invalid_referrals=(
                counts_map.get("RATE_LIMIT_HIT", 0)
                + counts_map.get("INVALID_REFERRAL_CLICK", 0)
            ),
            total_alerts=total_alerts,
            payment_failure_rate=payment_failure_rate,
        ),
        by_category=[
            SecurityCategoryOut(category=cat, count=cnt) for cat, cnt in category_rows
        ],
        daily_trend=[
            SecurityDailyTrendOut(date=day, count=cnt) for day, cnt in daily_rows
        ],
        top_suspicious_ips=[
            SuspiciousIpOut(ip_address=ip, count=cnt) for ip, cnt in ip_rows
        ],
        recent_logs=[
            SecurityLogItemOut(
                id=log.id,
                event_category=log.event_category,
                severity=log.severity,
                ip_address=log.ip_address,
                user_id=log.user_id,
                details=dict(log.details or {}),
                created_at=log.created_at,
            )
            for log in recent_models
        ],
    )


def get_drilldown(
    db: Session,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    category: str | None = None,
    utm_source: str | None = None,
    order_source: str | None = None,
    province: str | None = None,
    limit: int = 30,
) -> DrilldownOut:
    """Return detailed order rows matching active dashboard and cross-filter selections."""
    filters = build_order_filters(
        date_from=date_from,
        date_to=date_to,
        category=category,
        utm_source=utm_source,
        order_source=order_source,
        province=province,
    )
    total_matching, orders = analytics_repo.get_drilldown_orders(
        db, filters, limit=limit
    )

    items_out: list[DrilldownOrderOut] = []
    for order in orders:
        summary = ", ".join(
            f"{item.product_name_snapshot} x{item.quantity}" for item in order.items
        )
        items_out.append(
            DrilldownOrderOut(
                order_code=order.order_code,
                created_at=order.created_at,
                receiver_name=order.receiver_name,
                shipping_province=order.shipping_province,
                order_source=order.order_source,
                utm_source=order.utm_source,
                status=order.status,
                total_amount=int(order.total_amount),
                items_summary=summary,
            )
        )

    return DrilldownOut(total_matching=total_matching, orders=items_out)
