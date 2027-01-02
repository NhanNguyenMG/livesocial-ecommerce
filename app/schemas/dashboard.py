"""Pydantic v2 response schemas for the Sprint 5 Admin Interactive BI Dashboard APIs."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class FilterOptionsOut(BaseModel):
    categories: list[str]
    utm_sources: list[str]
    provinces: list[str]


class DashboardOverviewOut(BaseModel):
    total_revenue: int
    total_orders: int
    delivered_orders: int
    confirmed_orders: int
    cancelled_orders: int
    live_orders: int
    web_orders: int
    avg_order_value: int
    live_success_rate: float
    peak_ccv: int
    security_alert_count: int
    filter_options: FilterOptionsOut


class LiveSessionOptionOut(BaseModel):
    id: int
    title: str
    slug: str
    status: str


class LiveTimelinePointOut(BaseModel):
    minute_label: str
    recorded_minute: datetime
    ccv_count: int
    comment_count: int
    order_count: int
    revenue_amount: int


class LiveTimelineOut(BaseModel):
    selected_session: LiveSessionOptionOut | None
    sessions: list[LiveSessionOptionOut]
    points: list[LiveTimelinePointOut]


class FunnelStageOut(BaseModel):
    stage: str
    label: str
    count: int
    conversion_rate: float


class FunnelOut(BaseModel):
    stages: list[FunnelStageOut]


class LiveConversionSummaryOut(BaseModel):
    success_count: int
    cancelled_count: int
    pending_count: int
    total_count: int
    success_rate: float
    cancel_rate: float


class CancelReasonOut(BaseModel):
    reason: str
    count: int


class MonthlyConversionOut(BaseModel):
    month: str
    success_count: int
    cancelled_count: int


class LiveConversionOut(BaseModel):
    summary: LiveConversionSummaryOut
    cancel_reasons: list[CancelReasonOut]
    monthly_trend: list[MonthlyConversionOut]


class UtmChannelOut(BaseModel):
    utm_source: str
    orders: int
    revenue: int


class ProvinceMetricOut(BaseModel):
    province: str
    orders: int
    revenue: int


class TrafficGeoOut(BaseModel):
    utm_channels: list[UtmChannelOut]
    provinces: list[ProvinceMetricOut]
    selected_utm: str | None = None
    selected_province: str | None = None


class SecuritySummaryOut(BaseModel):
    payment_checksum_fail: int
    login_anomalies: int
    suspicious_cancels: int
    spam_and_invalid_referrals: int
    total_alerts: int
    payment_failure_rate: float


class SecurityCategoryOut(BaseModel):
    category: str
    count: int


class SecurityDailyTrendOut(BaseModel):
    date: str
    count: int


class SuspiciousIpOut(BaseModel):
    ip_address: str
    count: int


class SecurityLogItemOut(BaseModel):
    id: int
    event_category: str
    severity: str
    ip_address: str
    user_id: int | None
    details: dict[str, Any]
    created_at: datetime


class SecurityMonitorOut(BaseModel):
    summary: SecuritySummaryOut
    by_category: list[SecurityCategoryOut]
    daily_trend: list[SecurityDailyTrendOut]
    top_suspicious_ips: list[SuspiciousIpOut]
    recent_logs: list[SecurityLogItemOut]


class DrilldownOrderOut(BaseModel):
    order_code: str
    created_at: datetime
    receiver_name: str
    shipping_province: str
    order_source: str
    utm_source: str | None
    status: str
    total_amount: int
    items_summary: str


class DrilldownOut(BaseModel):
    total_matching: int
    orders: list[DrilldownOrderOut]
