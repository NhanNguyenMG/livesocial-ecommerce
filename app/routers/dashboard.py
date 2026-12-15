"""Admin Interactive BI Dashboard REST endpoints (/api/dashboard/*)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.models import User
from app.schemas.dashboard import (
    DashboardOverviewOut,
    DrilldownOut,
    FunnelOut,
    LiveConversionOut,
    LiveTimelineOut,
    SecurityMonitorOut,
    TrafficGeoOut,
)
from app.services import analytics_service

router = APIRouter(prefix="/api/dashboard", tags=["BI Dashboard"])


@router.get("/overview", response_model=DashboardOverviewOut)
def dashboard_overview(
    date_from: str | None = None,
    date_to: str | None = None,
    category: str | None = None,
    utm_source: str | None = None,
    order_source: str | None = None,
    province: str | None = None,
    _: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> DashboardOverviewOut:
    """Return global KPI metrics and filter dropdown options for Admin BI Dashboard."""
    return analytics_service.get_overview(
        db,
        date_from=date_from,
        date_to=date_to,
        category=category,
        utm_source=utm_source,
        order_source=order_source,
        province=province,
    )


@router.get("/live-timeline", response_model=LiveTimelineOut)
def dashboard_live_timeline(
    session_id: int | None = None,
    _: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> LiveTimelineOut:
    """Return per-minute CCV, comment velocity, and revenue for a livestream session."""
    return analytics_service.get_live_timeline(db, session_id=session_id)


@router.get("/funnel", response_model=FunnelOut)
def dashboard_funnel(
    date_from: str | None = None,
    date_to: str | None = None,
    utm_source: str | None = None,
    _: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> FunnelOut:
    """Return the 4-stage behavioral conversion funnel from EventLog records."""
    return analytics_service.get_funnel(
        db,
        date_from=date_from,
        date_to=date_to,
        utm_source=utm_source,
    )


@router.get("/live-conversion", response_model=LiveConversionOut)
def dashboard_live_conversion(
    date_from: str | None = None,
    date_to: str | None = None,
    category: str | None = None,
    utm_source: str | None = None,
    order_source: str | None = None,
    province: str | None = None,
    _: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> LiveConversionOut:
    """Return order conversion vs cancellation rates, top reasons, and monthly trend."""
    return analytics_service.get_live_conversion(
        db,
        date_from=date_from,
        date_to=date_to,
        category=category,
        utm_source=utm_source,
        order_source=order_source,
        province=province,
    )


@router.get("/traffic-geo", response_model=TrafficGeoOut)
def dashboard_traffic_geo(
    date_from: str | None = None,
    date_to: str | None = None,
    category: str | None = None,
    utm_source: str | None = None,
    order_source: str | None = None,
    province: str | None = None,
    _: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> TrafficGeoOut:
    """Return cross-filterable UTM channel attribution and Vietnam province metrics."""
    return analytics_service.get_traffic_geo(
        db,
        date_from=date_from,
        date_to=date_to,
        category=category,
        utm_source=utm_source,
        order_source=order_source,
        province=province,
    )


@router.get("/security-monitor", response_model=SecurityMonitorOut)
def dashboard_security_monitor(
    date_from: str | None = None,
    date_to: str | None = None,
    _: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> SecurityMonitorOut:
    """Return operational security alerts, payment failure rate, and recent audit logs."""
    return analytics_service.get_security_monitor(
        db,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/drilldown", response_model=DrilldownOut)
def dashboard_drilldown(
    date_from: str | None = None,
    date_to: str | None = None,
    category: str | None = None,
    utm_source: str | None = None,
    order_source: str | None = None,
    province: str | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    _: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> DrilldownOut:
    """Return detailed order records matching active dashboard filters for drill-down."""
    return analytics_service.get_drilldown(
        db,
        date_from=date_from,
        date_to=date_to,
        category=category,
        utm_source=utm_source,
        order_source=order_source,
        province=province,
        limit=limit,
    )
