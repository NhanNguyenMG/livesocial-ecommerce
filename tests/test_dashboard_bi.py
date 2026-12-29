"""Integration tests for Sprint 5 Admin Interactive BI Dashboard APIs (/api/dashboard/*)."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.main import app
from app.models import (
    Brand,
    EventLog,
    LiveMetricPerMinute,
    LiveSession,
    Order,
    OrderItem,
    Payment,
    Product,
    SecurityAuditLog,
    User,
    WarrantyPolicy,
)
from app.routers import dashboard

DASHBOARD_PATHS = [
    "/api/dashboard/overview",
    "/api/dashboard/live-timeline",
    "/api/dashboard/funnel",
    "/api/dashboard/live-conversion",
    "/api/dashboard/traffic-geo",
    "/api/dashboard/security-monitor",
    "/api/dashboard/drilldown",
]


@pytest.fixture(autouse=True)
def _mount_dashboard_router() -> None:
    """Ensure dashboard router is attached even before app/main.py registers it."""
    if not any(
        getattr(route, "path", None) == "/api/dashboard/overview"
        for route in app.routes
    ):
        app.include_router(dashboard.router)


def _create_user_and_login(
    client: TestClient,
    db: Session,
    email: str,
    *,
    role: str = "CUSTOMER",
    full_name: str = "Test User",
) -> User:
    user = User(
        full_name=full_name,
        email=email,
        password_hash=hash_password("Password123!"),
        role=role,
        referral_code=f"REF-{abs(hash(email)) % 1000000:06d}",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert res.status_code == 200
    return user


def _seed_bi_dataset(db: Session) -> dict[str, object]:
    """Seed realistic multi-channel, multi-province, live & web BI fixtures."""
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    today = now
    yesterday = now - timedelta(days=1)
    prev_month = (now.replace(day=15) - timedelta(days=32)).replace(hour=12, minute=0)

    admin = User(
        full_name="Admin BI",
        email="bi_admin@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="ADMIN",
        referral_code="REF-BIADMIN",
    )
    host = User(
        full_name="Host Live",
        email="bi_host@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="HOST",
        referral_code="REF-BIHOST",
    )
    cust1 = User(
        full_name="Nguyễn Văn A",
        email="bi_cust1@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="CUSTOMER",
        referral_code="REF-BICUST1",
    )
    cust2 = User(
        full_name="Trần Thị B",
        email="bi_cust2@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="CUSTOMER",
        referral_code="REF-BICUST2",
    )
    db.add_all([admin, host, cust1, cust2])
    db.flush()

    brand = Brand(name="Apple", slug="apple-bi")
    warranty = WarrantyPolicy(
        name="12 Months Official",
        duration_months=12,
        coverage="Official warranty",
    )
    db.add_all([brand, warranty])
    db.flush()

    phone = Product(
        sku="SKU-BI-001",
        live_code="DT01",
        name="iPhone 16 Pro Max 256GB",
        slug="iphone-16-pro-max-bi",
        price=Decimal("20000000"),
        stock_quantity=20,
        category="SMARTPHONE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
    )
    earphone = Product(
        sku="SKU-BI-002",
        live_code="TN01",
        name="AirPods Pro 2 USB-C",
        slug="airpods-pro-2-bi",
        price=Decimal("5000000"),
        stock_quantity=30,
        category="EARPHONE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
    )
    db.add_all([phone, earphone])
    db.flush()

    ended_session = LiveSession(
        host_id=host.id,
        title="Flash Sale Cuối Tuần",
        slug="flash-sale-cuoi-tuan-bi",
        video_url="/static/video/demo-live.mp4",
        status="ENDED",
        scheduled_at=yesterday,
        started_at=yesterday,
        ended_at=yesterday + timedelta(minutes=45),
        pinned_product_id=phone.id,
    )
    scheduled_session = LiveSession(
        host_id=host.id,
        title="Phiên Sắp Phát",
        slug="phien-sap-phat-bi",
        video_url="/static/video/demo-live.mp4",
        status="SCHEDULED",
        scheduled_at=now + timedelta(hours=2),
        pinned_product_id=phone.id,
    )
    db.add_all([ended_session, scheduled_session])
    db.flush()

    metrics = [
        LiveMetricPerMinute(
            live_session_id=ended_session.id,
            recorded_minute=yesterday + timedelta(minutes=1),
            ccv_count=80,
            comment_count=12,
            order_count=1,
            revenue_amount=Decimal("20000000"),
        ),
        LiveMetricPerMinute(
            live_session_id=ended_session.id,
            recorded_minute=yesterday + timedelta(minutes=2),
            ccv_count=145,
            comment_count=28,
            order_count=3,
            revenue_amount=Decimal("45000000"),
        ),
        LiveMetricPerMinute(
            live_session_id=ended_session.id,
            recorded_minute=yesterday + timedelta(minutes=3),
            ccv_count=110,
            comment_count=19,
            order_count=2,
            revenue_amount=Decimal("30000000"),
        ),
    ]
    db.add_all(metrics)

    # Orders:
    # 1) LIVE DELIVERED tiktok HCM (Smartphone 20M)
    # 2) LIVE CONFIRMED facebook Hanoi (Earphone 5M)
    # 3) LIVE CANCELLED tiktok HCM with explicit reason (Smartphone 20M, Payment FAILED checksum_valid=False)
    # 4) LIVE CANCELLED facebook Hanoi with NULL reason (Earphone 5M, Payment PENDING) - older month!
    # 5) WEB DELIVERED tiktok HCM (Smartphone 20M + Earphone 5M = 25M) - tests multi-item no fan-out!
    # 6) WEB PENDING facebook Hanoi (Earphone 5M, Payment FAILED)
    orders_data = [
        (
            "ORD-BI-001",
            cust1,
            "TP. Hồ Chí Minh",
            "LIVE",
            "tiktok",
            "DELIVERED",
            None,
            Decimal("20000000"),
            today,
            [(phone, 1, Decimal("20000000"))],
            ("SUCCESS", True),
        ),
        (
            "ORD-BI-002",
            cust2,
            "Hà Nội",
            "LIVE",
            "facebook",
            "CONFIRMED",
            None,
            Decimal("5000000"),
            yesterday,
            [(earphone, 1, Decimal("5000000"))],
            ("SUCCESS", True),
        ),
        (
            "ORD-BI-003",
            cust1,
            "TP. Hồ Chí Minh",
            "LIVE",
            "tiktok",
            "CANCELLED",
            "Quá thời gian giữ hàng 15 phút sau Live",
            Decimal("20000000"),
            yesterday,
            [(phone, 1, Decimal("20000000"))],
            ("FAILED", False),
        ),
        (
            "ORD-BI-004",
            cust2,
            "Hà Nội",
            "LIVE",
            "facebook",
            "CANCELLED",
            None,
            Decimal("5000000"),
            prev_month,
            [(earphone, 1, Decimal("5000000"))],
            ("PENDING", True),
        ),
        (
            "ORD-BI-005",
            cust1,
            "TP. Hồ Chí Minh",
            "WEB",
            "tiktok",
            "DELIVERED",
            None,
            Decimal("25000000"),
            today,
            [(phone, 1, Decimal("20000000")), (earphone, 1, Decimal("5000000"))],
            ("SUCCESS", True),
        ),
        (
            "ORD-BI-006",
            cust2,
            "Hà Nội",
            "WEB",
            "facebook",
            "PENDING",
            None,
            Decimal("5000000"),
            today,
            [(earphone, 1, Decimal("5000000"))],
            ("FAILED", True),
        ),
    ]

    for (
        code,
        buyer,
        prov,
        src,
        utm,
        ord_status,
        cancel_reason,
        total_amt,
        created_dt,
        line_specs,
        (pay_status, checksum_ok),
    ) in orders_data:
        order = Order(
            order_code=code,
            user_id=buyer.id,
            receiver_name=buyer.full_name,
            receiver_phone="0901112233",
            shipping_address_text="01 Đường Mẫu",
            shipping_province=prov,
            subtotal_amount=total_amt,
            discount_amount=Decimal("0"),
            shipping_fee=Decimal("0"),
            total_amount=total_amt,
            status=ord_status,
            order_source=src,
            live_session_id=ended_session.id if src == "LIVE" else None,
            utm_source=utm,
            cancel_reason=cancel_reason,
            created_at=created_dt,
            updated_at=created_dt,
            items=[
                OrderItem(
                    product_id=prod.id,
                    product_name_snapshot=prod.name,
                    unit_price=unit_p,
                    quantity=qty,
                    subtotal=unit_p * qty,
                )
                for prod, qty, unit_p in line_specs
            ],
            payment=Payment(
                method="E_WALLET",
                gateway="VNPAY",
                amount=total_amt,
                status=pay_status,
                checksum_valid=checksum_ok,
                created_at=created_dt,
            ),
        )
        db.add(order)

    # Funnel EventLogs: tiktok (visit=6, engage=3, intent=2, purchase=1), facebook (visit=2, engage=1, intent=1, purchase=1)
    event_specs = [
        ("page_view", "tiktok", today),
        ("page_view", "tiktok", today),
        ("page_view", "tiktok", today),
        ("page_view", "tiktok", yesterday),
        ("join_live", "tiktok", today),
        ("join_live", "tiktok", yesterday),
        ("product_view", "tiktok", today),
        ("product_view", "tiktok", today),
        ("comment_order", "tiktok", yesterday),
        ("add_to_cart", "tiktok", today),
        ("begin_checkout", "tiktok", today),
        ("purchase", "tiktok", today),
        ("page_view", "facebook", today),
        ("page_view", "facebook", yesterday),
        ("product_view", "facebook", yesterday),
        ("add_to_cart", "facebook", yesterday),
        ("purchase", "facebook", yesterday),
    ]
    for idx, (evt_type, utm, ts) in enumerate(event_specs, start=1):
        db.add(
            EventLog(
                session_id=f"sess-bi-{idx}",
                event_type=evt_type,
                utm_source=utm,
                device_type="mobile",
                created_at=ts,
            )
        )

    # SecurityAuditLogs (8 total across categories and IPs)
    sec_specs = [
        ("PAYMENT_CHECKSUM_FAIL", "CRITICAL", "10.0.0.1", today),
        ("PAYMENT_CHECKSUM_FAIL", "CRITICAL", "10.0.0.2", yesterday),
        ("LOGIN_FAILED", "LOW", "10.0.0.1", today),
        ("LOGIN_FAILED", "LOW", "10.0.0.1", yesterday),
        ("ACCOUNT_LOCKED", "HIGH", "10.0.0.1", today),
        ("SUSPICIOUS_CANCEL", "HIGH", "10.0.0.3", yesterday),
        ("RATE_LIMIT_HIT", "MEDIUM", "10.0.0.2", today),
        ("INVALID_REFERRAL_CLICK", "MEDIUM", "10.0.0.4", yesterday),
    ]
    for cat, sev, ip_addr, ts in sec_specs:
        db.add(
            SecurityAuditLog(
                user_id=cust1.id,
                ip_address=ip_addr,
                event_category=cat,
                severity=sev,
                details={"source": "test", "category": cat},
                created_at=ts,
            )
        )

    db.commit()
    return {
        "admin": admin,
        "host": host,
        "cust1": cust1,
        "ended_session": ended_session,
        "scheduled_session": scheduled_session,
        "today": today,
        "yesterday": yesterday,
        "prev_month": prev_month,
    }


def test_dashboard_endpoints_require_admin_role(
    client: TestClient, db_session: Session
) -> None:
    for path in DASHBOARD_PATHS:
        res = client.get(path)
        assert res.status_code == 401, f"Expected 401 on {path}, got {res.status_code}"

    _create_user_and_login(client, db_session, "dash_cust@techlive.vn", role="CUSTOMER")
    for path in DASHBOARD_PATHS:
        res = client.get(path)
        assert res.status_code == 403, f"Expected 403 for CUSTOMER on {path}"

    _create_user_and_login(client, db_session, "dash_host@techlive.vn", role="HOST")
    for path in DASHBOARD_PATHS:
        res = client.get(path)
        assert res.status_code == 403, f"Expected 403 for HOST on {path}"


def test_dashboard_overview_and_filters(
    client: TestClient, db_session: Session
) -> None:
    seeded = _seed_bi_dataset(db_session)
    login_res = client.post(
        "/api/auth/login",
        json={"email": "bi_admin@techlive.vn", "password": "Password123!"},
    )
    assert login_res.status_code == 200

    res = client.get("/api/dashboard/overview")
    assert res.status_code == 200
    data = res.json()

    # Non-cancelled orders: ORD-001 (20M) + ORD-002 (5M) + ORD-005 (25M) + ORD-006 (5M) = 55M
    assert data["total_revenue"] == 55_000_000
    assert data["total_orders"] == 6
    assert data["delivered_orders"] == 2
    assert data["confirmed_orders"] == 3  # 2 DELIVERED + 1 CONFIRMED
    assert data["cancelled_orders"] == 2
    assert data["live_orders"] == 4
    assert data["web_orders"] == 2
    assert data["avg_order_value"] == 55_000_000 // 4
    assert data["live_success_rate"] == 50.0  # 2 non-cancelled / 4 live
    assert data["peak_ccv"] == 145
    assert data["security_alert_count"] == 8
    assert data["filter_options"]["categories"] == [
        "SMARTPHONE",
        "TABLET",
        "EARPHONE",
        "CHARGER",
        "CABLE",
    ]
    assert data["filter_options"]["utm_sources"] == ["facebook", "tiktok"]
    assert data["filter_options"]["provinces"] == ["Hà Nội", "TP. Hồ Chí Minh"]

    # Category filter uses Order.id IN (...) so multi-item ORD-005 keeps exact 25M total without duplication
    cat_res = client.get("/api/dashboard/overview?category=SMARTPHONE")
    assert cat_res.status_code == 200
    cat_data = cat_res.json()
    assert cat_data["total_orders"] == 3  # ORD-001, ORD-003 (cancelled), ORD-005
    assert cat_data["total_revenue"] == 45_000_000

    # Cross-filters: utm_source, province, order_source, date range
    utm_res = client.get("/api/dashboard/overview?utm_source=facebook")
    assert utm_res.status_code == 200
    assert utm_res.json()["total_orders"] == 3
    assert utm_res.json()["total_revenue"] == 10_000_000

    prov_res = client.get("/api/dashboard/overview?province=TP.%20H%E1%BB%93%20Ch%C3%AD%20Minh&order_source=WEB")
    assert prov_res.status_code == 200
    assert prov_res.json()["total_orders"] == 1
    assert prov_res.json()["total_revenue"] == 25_000_000

    today_str = seeded["today"].strftime("%Y-%m-%d")  # type: ignore[union-attr]
    date_res = client.get(
        f"/api/dashboard/overview?date_from={today_str}&date_to={today_str}"
    )
    assert date_res.status_code == 200
    assert date_res.json()["total_orders"] == 3  # ORD-001, ORD-005, ORD-006
    assert date_res.json()["total_revenue"] == 50_000_000

    bad_date = client.get("/api/dashboard/overview?date_from=not-a-date")
    assert bad_date.status_code == 422


def test_dashboard_live_timeline_selection_and_points(
    client: TestClient, db_session: Session
) -> None:
    seeded = _seed_bi_dataset(db_session)
    client.post(
        "/api/auth/login",
        json={"email": "bi_admin@techlive.vn", "password": "Password123!"},
    )

    ended: LiveSession = seeded["ended_session"]  # type: ignore[assignment]
    scheduled: LiveSession = seeded["scheduled_session"]  # type: ignore[assignment]

    # Without session_id and no LIVE session, prefers most recent session with metrics over newer SCHEDULED session
    res = client.get("/api/dashboard/live-timeline")
    assert res.status_code == 200
    data = res.json()
    assert data["selected_session"]["id"] == ended.id
    assert [s["id"] for s in data["sessions"]] == [scheduled.id, ended.id]
    assert len(data["points"]) == 3
    assert [p["ccv_count"] for p in data["points"]] == [80, 145, 110]
    assert [p["revenue_amount"] for p in data["points"]] == [
        20_000_000,
        45_000_000,
        30_000_000,
    ]
    assert len(data["points"][0]["minute_label"]) == 5
    assert ":" in data["points"][0]["minute_label"]

    # Explicit session_id selects scheduled session (with 0 points)
    sched_res = client.get(f"/api/dashboard/live-timeline?session_id={scheduled.id}")
    assert sched_res.status_code == 200
    assert sched_res.json()["selected_session"]["id"] == scheduled.id
    assert sched_res.json()["points"] == []

    # Active LIVE session takes precedence when present
    scheduled.status = "LIVE"
    db_session.commit()
    live_res = client.get("/api/dashboard/live-timeline")
    assert live_res.status_code == 200
    assert live_res.json()["selected_session"]["id"] == scheduled.id


def test_dashboard_funnel_and_utm_filter(
    client: TestClient, db_session: Session
) -> None:
    _seed_bi_dataset(db_session)
    client.post(
        "/api/auth/login",
        json={"email": "bi_admin@techlive.vn", "password": "Password123!"},
    )

    res = client.get("/api/dashboard/funnel")
    assert res.status_code == 200
    stages = res.json()["stages"]
    assert [s["stage"] for s in stages] == ["visit", "engage", "intent", "purchase"]
    assert [s["count"] for s in stages] == [8, 4, 3, 2]
    assert [s["conversion_rate"] for s in stages] == [100.0, 50.0, 37.5, 25.0]
    assert stages[0]["label"] == "Tiếp cận (Web / Phòng Live)"
    assert stages[3]["label"] == "Thanh toán Thành công"

    tiktok_res = client.get("/api/dashboard/funnel?utm_source=tiktok")
    assert tiktok_res.status_code == 200
    tiktok_stages = tiktok_res.json()["stages"]
    assert [s["count"] for s in tiktok_stages] == [6, 3, 2, 1]
    assert tiktok_stages[0]["conversion_rate"] == 100.0
    assert tiktok_stages[1]["conversion_rate"] == 50.0

    # Empty event logs for an unknown UTM yields 0s without division error
    empty_res = client.get("/api/dashboard/funnel?utm_source=nonexistent")
    assert empty_res.status_code == 200
    assert [s["count"] for s in empty_res.json()["stages"]] == [0, 0, 0, 0]
    assert [s["conversion_rate"] for s in empty_res.json()["stages"]] == [0.0, 0.0, 0.0, 0.0]


def test_dashboard_live_conversion_reasons_and_monthly_trend(
    client: TestClient, db_session: Session
) -> None:
    seeded = _seed_bi_dataset(db_session)
    client.post(
        "/api/auth/login",
        json={"email": "bi_admin@techlive.vn", "password": "Password123!"},
    )

    # Default (order_source omitted / ALL) focuses on LIVE orders
    res = client.get("/api/dashboard/live-conversion")
    assert res.status_code == 200
    data = res.json()
    assert data["summary"] == {
        "success_count": 2,
        "cancelled_count": 2,
        "pending_count": 0,
        "total_count": 4,
        "success_rate": 50.0,
        "cancel_rate": 50.0,
    }
    reasons_map = {r["reason"]: r["count"] for r in data["cancel_reasons"]}
    assert reasons_map == {
        "Quá thời gian giữ hàng 15 phút sau Live": 1,
        "Lý do khác": 1,
    }
    months = [m["month"] for m in data["monthly_trend"]]
    assert months == sorted(months)
    prev_m = seeded["prev_month"].strftime("%Y-%m")  # type: ignore[union-attr]
    curr_m = seeded["today"].strftime("%Y-%m")  # type: ignore[union-attr]
    assert prev_m in months and curr_m in months

    # Explicit WEB order_source switches conversion summary to WEB orders
    # ORD-BI-005 is DELIVERED and ORD-BI-006 is PENDING (must NOT be counted as success)
    web_res = client.get("/api/dashboard/live-conversion?order_source=WEB")
    assert web_res.status_code == 200
    assert web_res.json()["summary"] == {
        "success_count": 1,
        "cancelled_count": 0,
        "pending_count": 1,
        "total_count": 2,
        "success_rate": 50.0,
        "cancel_rate": 0.0,
    }

    # Add a PENDING LIVE draft order and verify it increments pending_count without inflating success_count
    pending_live_order = Order(
        order_code="ORD-BI-LIVE-PEND",
        user_id=seeded["cust1"].id,  # type: ignore[union-attr]
        receiver_name="Nguyễn Văn A",
        receiver_phone="0901234567",
        shipping_address_text="123 Lê Lợi, TP.HCM",
        shipping_province="TP. Hồ Chí Minh",
        order_source="LIVE",
        utm_source="tiktok",
        status="PENDING",
        subtotal_amount=Decimal("5000000"),
        discount_amount=Decimal("0"),
        shipping_fee=Decimal("0"),
        total_amount=Decimal("5000000"),
        created_at=seeded["today"],  # type: ignore[arg-type]
    )
    db_session.add(pending_live_order)
    db_session.commit()

    live_with_pending = client.get("/api/dashboard/live-conversion")
    assert live_with_pending.status_code == 200
    assert live_with_pending.json()["summary"] == {
        "success_count": 2,
        "cancelled_count": 2,
        "pending_count": 1,
        "total_count": 5,
        "success_rate": 40.0,
        "cancel_rate": 40.0,
    }
    overview_with_pending = client.get("/api/dashboard/overview")
    assert overview_with_pending.status_code == 200
    assert overview_with_pending.json()["live_success_rate"] == 40.0


def test_dashboard_traffic_geo_cross_filtering(
    client: TestClient, db_session: Session
) -> None:
    _seed_bi_dataset(db_session)
    client.post(
        "/api/auth/login",
        json={"email": "bi_admin@techlive.vn", "password": "Password123!"},
    )

    # Selecting utm_source=tiktok keeps all utm_channels clickable, while filtering provinces to tiktok only
    utm_res = client.get("/api/dashboard/traffic-geo?utm_source=tiktok")
    assert utm_res.status_code == 200
    utm_data = utm_res.json()
    assert utm_data["selected_utm"] == "tiktok"
    assert {c["utm_source"] for c in utm_data["utm_channels"]} == {"tiktok", "facebook"}
    assert utm_data["provinces"] == [
        {"province": "TP. Hồ Chí Minh", "orders": 3, "revenue": 45_000_000}
    ]

    # Selecting province=Hà Nội keeps all provinces clickable, while filtering utm_channels to Hà Nội only
    prov_res = client.get("/api/dashboard/traffic-geo?province=H%C3%A0%20N%E1%BB%99i")
    assert prov_res.status_code == 200
    prov_data = prov_res.json()
    assert prov_data["selected_province"] == "Hà Nội"
    assert {p["province"] for p in prov_data["provinces"]} == {"TP. Hồ Chí Minh", "Hà Nội"}
    assert prov_data["utm_channels"] == [
        {"utm_source": "facebook", "orders": 3, "revenue": 10_000_000}
    ]


def test_dashboard_security_monitor_and_drilldown(
    client: TestClient, db_session: Session
) -> None:
    _seed_bi_dataset(db_session)
    client.post(
        "/api/auth/login",
        json={"email": "bi_admin@techlive.vn", "password": "Password123!"},
    )

    sec_res = client.get("/api/dashboard/security-monitor")
    assert sec_res.status_code == 200
    sec_data = sec_res.json()
    assert sec_data["summary"] == {
        "payment_checksum_fail": 2,
        "login_anomalies": 3,
        "suspicious_cancels": 1,
        "spam_and_invalid_referrals": 2,
        "total_alerts": 8,
        "payment_failure_rate": 33.3,  # 2 failed / 6 payments
    }
    assert sec_data["top_suspicious_ips"][0] == {"ip_address": "10.0.0.1", "count": 4}
    assert len(sec_data["recent_logs"]) == 8
    assert len(sec_data["daily_trend"]) == 2
    assert [d["date"] for d in sec_data["daily_trend"]] == sorted(
        d["date"] for d in sec_data["daily_trend"]
    )

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    today_sec = client.get(
        f"/api/dashboard/security-monitor?date_from={today_str}&date_to={today_str}"
    )
    assert today_sec.status_code == 200
    assert today_sec.json()["summary"]["total_alerts"] == 4

    drill_res = client.get(
        "/api/dashboard/drilldown?utm_source=tiktok&order_source=LIVE&limit=1"
    )
    assert drill_res.status_code == 200
    drill_data = drill_res.json()
    assert drill_data["total_matching"] == 2
    assert len(drill_data["orders"]) == 1
    row = drill_data["orders"][0]
    assert row["order_code"] == "ORD-BI-001"
    assert row["order_source"] == "LIVE"
    assert row["utm_source"] == "tiktok"
    assert row["total_amount"] == 20_000_000
    assert "iPhone 16 Pro Max 256GB x1" in row["items_summary"]


def test_dashboard_empty_state_and_funnel_order_fallback(
    client: TestClient, db_session: Session
) -> None:
    admin = _create_user_and_login(
        client, db_session, "empty_admin@techlive.vn", role="ADMIN"
    )

    overview_res = client.get("/api/dashboard/overview")
    assert overview_res.status_code == 200
    overview = overview_res.json()
    assert overview["total_revenue"] == 0
    assert overview["total_orders"] == 0
    assert overview["avg_order_value"] == 0
    assert overview["live_success_rate"] == 0.0
    assert overview["peak_ccv"] == 0
    assert overview["security_alert_count"] == 0

    timeline_res = client.get("/api/dashboard/live-timeline")
    assert timeline_res.status_code == 200
    assert timeline_res.json() == {
        "selected_session": None,
        "sessions": [],
        "points": [],
    }

    # Add a non-cancelled order with utm_source=None and no EventLogs
    order = Order(
        order_code="ORD-BI-DIRECT",
        user_id=admin.id,
        receiver_name="Khách Trực Tiếp",
        receiver_phone="0909998888",
        shipping_address_text="10 Lê Lợi",
        shipping_province="Đà Nẵng",
        subtotal_amount=Decimal("1500000"),
        discount_amount=Decimal("0"),
        shipping_fee=Decimal("0"),
        total_amount=Decimal("1500000"),
        status="CONFIRMED",
        order_source="WEB",
        utm_source=None,
    )
    db_session.add(order)
    db_session.commit()

    funnel_res = client.get("/api/dashboard/funnel")
    assert funnel_res.status_code == 200
    stages = funnel_res.json()["stages"]
    assert [s["count"] for s in stages] == [0, 0, 0, 1]
    assert [s["conversion_rate"] for s in stages] == [0.0, 0.0, 0.0, 0.0]

    geo_res = client.get("/api/dashboard/traffic-geo")
    assert geo_res.status_code == 200
    assert geo_res.json()["utm_channels"] == [
        {"utm_source": "direct", "orders": 1, "revenue": 1_500_000}
    ]
    direct_overview = client.get("/api/dashboard/overview?utm_source=direct")
    assert direct_overview.status_code == 200
    assert direct_overview.json()["total_orders"] == 1
    assert direct_overview.json()["total_revenue"] == 1_500_000
