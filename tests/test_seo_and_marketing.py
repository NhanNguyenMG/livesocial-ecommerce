"""Tests for Sprint 4 Technical SEO, Marketing APIs, Referral Anti-Fraud, and tracker.js."""

from datetime import datetime, timezone
from decimal import Decimal
import xml.etree.ElementTree as ET

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import (
    Brand,
    Coupon,
    EventLog,
    LiveReminder,
    LiveSession,
    Product,
    ReferralClick,
    SecurityAuditLog,
    User,
    WarrantyPolicy,
)
from app.routers import marketing, seo

SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


@pytest.fixture(autouse=True, scope="module")
def _ensure_sprint4_routers_mounted() -> None:
    """Mount SEO and Marketing routers on app when running standalone before main.py integration."""
    existing_paths = {getattr(route, "path", None) for route in app.routes}
    if "/robots.txt" not in existing_paths:
        app.include_router(seo.router)
    if "/api/marketing/events" not in existing_paths:
        app.include_router(marketing.router)


def _seed_catalog_and_live(db: Session) -> dict[str, object]:
    now = datetime.now(timezone.utc)
    host = User(
        full_name="Host Sprint4",
        email="host_s4@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="HOST",
        referral_code="REF-HOSTS4",
    )
    referrer = User(
        full_name="Referrer Minh",
        email="referrer_s4@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="CUSTOMER",
        referral_code="REF-MINH01",
    )
    brand = Brand(name="Apple", slug="apple-s4")
    warranty = WarrantyPolicy(
        name="12 Months Official",
        duration_months=12,
        coverage="Manufacturer hardware warranty",
    )
    db.add_all([host, referrer, brand, warranty])
    db.flush()

    active_product = Product(
        sku="SKU-S4-ACTIVE",
        live_code="S4DT1",
        name="iPhone 16 Pro Max 256GB",
        slug="iphone-16-pro-max-s4",
        price=Decimal("31990000"),
        stock_quantity=10,
        category="SMARTPHONE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
    )
    special_slug_product = Product(
        sku="SKU-S4-AMP",
        live_code="S4CP1",
        name="USB-C Hub & Cable",
        slug="usb-c-hub&cable-s4",
        price=Decimal("490000"),
        stock_quantity=20,
        category="CABLE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
    )
    hidden_product = Product(
        sku="SKU-S4-HIDDEN",
        live_code="S4HID",
        name="Internal Prototype Phone",
        slug="internal-prototype-hidden",
        price=Decimal("9900000"),
        stock_quantity=5,
        category="SMARTPHONE",
        status="HIDDEN",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
    )
    out_of_stock_product = Product(
        sku="SKU-S4-OOS",
        live_code="S4OOS",
        name="Discontinued Charger",
        slug="discontinued-charger-oos",
        price=Decimal("290000"),
        stock_quantity=0,
        category="CHARGER",
        status="OUT_OF_STOCK",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
    )
    live_session = LiveSession(
        host_id=host.id,
        title="Sieu Sale Cuoi Nam",
        slug="sieu-sale-cuoi-nam",
        video_url="/static/video/demo-live.mp4",
        status="SCHEDULED",
        scheduled_at=now,
    )
    db.add_all(
        [
            active_product,
            special_slug_product,
            hidden_product,
            out_of_stock_product,
            live_session,
        ]
    )
    db.commit()
    return {
        "host": host,
        "referrer": referrer,
        "active_product": active_product,
        "special_slug_product": special_slug_product,
        "hidden_product": hidden_product,
        "out_of_stock_product": out_of_stock_product,
        "live_session": live_session,
    }


def test_robots_txt_exposes_directives_and_sitemap(client: TestClient) -> None:
    response = client.get("/robots.txt")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")

    body = response.text
    expected_sitemap = f"Sitemap: {settings.base_url.rstrip('/')}/sitemap.xml"
    for expected_line in (
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin/",
        "Disallow: /host/",
        "Disallow: /api/",
        expected_sitemap,
    ):
        assert expected_line in body


def test_sitemap_xml_includes_active_products_and_live_sessions_excludes_hidden(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_catalog_and_live(db_session)
    active_product: Product = fx["active_product"]  # type: ignore[assignment]
    special_product: Product = fx["special_slug_product"]  # type: ignore[assignment]
    hidden_product: Product = fx["hidden_product"]  # type: ignore[assignment]
    oos_product: Product = fx["out_of_stock_product"]  # type: ignore[assignment]
    live_session: LiveSession = fx["live_session"]  # type: ignore[assignment]

    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    assert "application/xml" in response.headers["content-type"]
    assert "/san-pham/usb-c-hub&amp;cable-s4" in response.text

    root = ET.fromstring(response.text)
    assert root.tag == f"{SITEMAP_NS}urlset"
    locs = [
        el.text or ""
        for el in root.findall(f".//{SITEMAP_NS}loc")
    ]
    base_url = settings.base_url.rstrip("/")

    assert f"{base_url}/" in locs
    assert f"{base_url}/san-pham" in locs
    assert f"{base_url}/live" in locs
    assert f"{base_url}/san-pham/{active_product.slug}" in locs
    assert f"{base_url}/san-pham/{special_product.slug}" in locs
    assert f"{base_url}/live/{live_session.slug}" in locs

    assert f"{base_url}/san-pham/{hidden_product.slug}" not in locs
    assert f"{base_url}/san-pham/{oos_product.slug}" not in locs


def test_live_reminder_registration_persists_and_is_idempotent(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_catalog_and_live(db_session)
    live_session: LiveSession = fx["live_session"]  # type: ignore[assignment]
    referrer: User = fx["referrer"]  # type: ignore[assignment]

    missing_res = client.post(
        "/api/live/999999/reminders",
        json={"email": "viewer@techlive.vn"},
    )
    assert missing_res.status_code == 404

    first = client.post(
        f"/api/live/{live_session.id}/reminders",
        json={
            "email": "  Viewer@TechLive.VN  ",
            "utm_source": "tiktok",
            "utm_campaign": "flash_dec",
        },
    )
    assert first.status_code == 201
    first_data = first.json()
    assert first_data["live_session_id"] == live_session.id
    assert first_data["email"] == "viewer@techlive.vn"
    assert first_data["utm_source"] == "tiktok"
    assert first_data["utm_campaign"] == "flash_dec"
    assert first_data["is_notified"] is False

    # Repeat registration for same (session_id, email) must succeed idempotently.
    token = create_access_token(referrer.id, referrer.role)
    client.cookies.set(settings.cookie_name, token)
    second = client.post(
        f"/api/live/{live_session.id}/reminders",
        json={
            "email": "viewer@techlive.vn",
            "utm_source": "facebook",
        },
    )
    assert second.status_code == 201
    second_data = second.json()
    assert second_data["id"] == first_data["id"]
    assert second_data["utm_source"] == "facebook"
    assert second_data["utm_campaign"] == "flash_dec"

    count = db_session.scalar(
        select(func.count(LiveReminder.id)).where(
            LiveReminder.live_session_id == live_session.id,
            LiveReminder.email == "viewer@techlive.vn",
        )
    )
    assert count == 1

    reminder = db_session.scalar(
        select(LiveReminder).where(LiveReminder.id == first_data["id"])
    )
    assert reminder is not None
    assert reminder.user_id == referrer.id


def test_marketing_events_persist_anonymous_and_authenticated_events(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_catalog_and_live(db_session)
    referrer: User = fx["referrer"]  # type: ignore[assignment]

    anon_res = client.post(
        "/api/marketing/events",
        json={
            "session_id": "tl_anon_session_01",
            "event_type": "page_view",
            "target_id": "/san-pham",
            "utm_source": "google",
            "utm_medium": "organic",
            "utm_campaign": "seo_2026",
            "device_type": "mobile",
        },
    )
    assert anon_res.status_code == 201
    anon_data = anon_res.json()
    assert anon_data["event_type"] == "page_view"
    assert anon_data["session_id"] == "tl_anon_session_01"

    anon_row = db_session.scalar(
        select(EventLog).where(EventLog.id == anon_data["id"])
    )
    assert anon_row is not None
    assert anon_row.user_id is None
    assert anon_row.utm_source == "google"
    assert anon_row.device_type == "mobile"
    assert anon_row.ip_address is not None

    token = create_access_token(referrer.id, referrer.role)
    client.cookies.set(settings.cookie_name, token)
    auth_res = client.post(
        "/api/marketing/events",
        json={
            "session_id": "tl_auth_session_02",
            "event_type": "add_to_cart",
            "target_id": "101",
            "device_type": "desktop",
        },
    )
    assert auth_res.status_code == 201
    auth_row = db_session.scalar(
        select(EventLog).where(EventLog.id == auth_res.json()["id"])
    )
    assert auth_row is not None
    assert auth_row.user_id == referrer.id
    assert auth_row.target_id == "101"

    invalid_res = client.post(
        "/api/marketing/events",
        json={
            "session_id": "abc",
            "event_type": "unknown_event",
        },
    )
    assert invalid_res.status_code == 422


def test_referral_flow_cookies_antifraud_and_three_click_100k_coupon(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_catalog_and_live(db_session)
    referrer: User = fx["referrer"]  # type: ignore[assignment]
    live_session: LiveSession = fx["live_session"]  # type: ignore[assignment]

    assert client.get("/api/marketing/referral/me").status_code == 401
    assert client.get("/r/REF-UNKNOWN99", follow_redirects=False).status_code == 404

    # 1. Valid click from Visitor IP #1 redirects 302 and sets 7-day attribution cookies.
    with TestClient(app, client=("203.0.113.11", 50001)) as visitor1:
        res1 = visitor1.get(
            f"/r/{referrer.referral_code.lower()}?session_id={live_session.id}",
            headers={"User-Agent": "Mozilla/5.0 VisitorOne"},
            follow_redirects=False,
        )
    assert res1.status_code == 302
    assert res1.headers["location"] == f"/live/{live_session.slug}"

    set_cookie_header = ", ".join(res1.headers.get_list("set-cookie"))
    assert f"referrer_user_id={referrer.id}" in set_cookie_header
    assert "utm_source=referral" in set_cookie_header
    assert "utm_campaign=live_referral" in set_cookie_header
    assert "Max-Age=604800" in set_cookie_header
    assert "httponly" not in set_cookie_header.lower()

    # 2. Duplicate click from same Visitor IP #1 within 24h is flagged INVALID + audit logged.
    with TestClient(app, client=("203.0.113.11", 50002)) as visitor1_repeat:
        res_dup = visitor1_repeat.get(
            f"/api/marketing/r/{referrer.referral_code}",
            follow_redirects=False,
        )
    assert res_dup.status_code == 302
    assert res_dup.headers["location"] == "/live"

    # 3. Self-referral while logged in as referrer from a distinct IP is flagged SELF_REFERRAL.
    referrer_token = create_access_token(referrer.id, referrer.role)
    with TestClient(app, client=("203.0.113.99", 50003)) as self_client:
        self_client.cookies.set(settings.cookie_name, referrer_token)
        res_self = self_client.get(
            f"/r/{referrer.referral_code}?session_id={live_session.id}",
            follow_redirects=False,
        )
    assert res_self.status_code == 302

    clicks = db_session.scalars(
        select(ReferralClick)
        .where(ReferralClick.referrer_user_id == referrer.id)
        .order_by(ReferralClick.id.asc())
    ).all()
    assert len(clicks) == 3
    assert clicks[0].is_valid is True
    assert clicks[0].invalid_reason is None
    assert clicks[1].is_valid is False
    assert clicks[1].invalid_reason == "DUPLICATE_IP_24H"
    assert clicks[2].is_valid is False
    assert clicks[2].invalid_reason == "SELF_REFERRAL"

    audit_logs = db_session.scalars(
        select(SecurityAuditLog)
        .where(
            SecurityAuditLog.user_id == referrer.id,
            SecurityAuditLog.event_category == "INVALID_REFERRAL_CLICK",
        )
        .order_by(SecurityAuditLog.id.asc())
    ).all()
    assert len(audit_logs) == 2
    assert all(log.severity == "MEDIUM" for log in audit_logs)
    assert [log.details["invalid_reason"] for log in audit_logs] == [
        "DUPLICATE_IP_24H",
        "SELF_REFERRAL",
    ]

    # Check status before 3 valid clicks are reached: no coupon yet.
    client.cookies.set(settings.cookie_name, referrer_token)
    status_before = client.get("/api/marketing/referral/me")
    assert status_before.status_code == 200
    assert status_before.json()["valid_clicks"] == 1
    assert status_before.json()["invalid_clicks"] == 2
    assert status_before.json()["target_clicks"] == 3
    assert status_before.json()["reward_coupon_code"] is None

    # 4. Two more distinct valid visitor IPs unlock REF100K-{user.id}.
    with TestClient(app, client=("203.0.113.12", 50004)) as visitor2:
        assert (
            visitor2.get(
                f"/r/{referrer.referral_code}?session_id={live_session.id}",
                follow_redirects=False,
            ).status_code
            == 302
        )

    with TestClient(app, client=("203.0.113.13", 50005)) as visitor3:
        assert (
            visitor3.get(
                f"/r/{referrer.referral_code}?session_id={live_session.id}",
                follow_redirects=False,
            ).status_code
            == 302
        )

    expected_code = f"REF100K-{referrer.id}"
    coupon = db_session.scalar(select(Coupon).where(Coupon.code == expected_code))
    assert coupon is not None
    assert coupon.discount_type == "FIXED_AMOUNT"
    assert coupon.discount_value == Decimal("100000")
    assert coupon.min_order_amount == Decimal("500000")
    assert coupon.usage_limit == 1
    assert coupon.voucher_type == "REFERRAL"
    assert coupon.is_active is True

    status_after = client.get(
        f"/api/marketing/referral/me?session_id={live_session.id}"
    )
    assert status_after.status_code == 200
    data_after = status_after.json()
    assert data_after["valid_clicks"] == 3
    assert data_after["invalid_clicks"] == 2
    assert data_after["target_clicks"] == 3
    assert data_after["reward_coupon_code"] == expected_code
    assert (
        data_after["share_url"]
        == f"{settings.base_url.rstrip('/')}/r/{referrer.referral_code}?session_id={live_session.id}"
    )

    # 5. A 4th valid visitor click remains idempotent and does not duplicate the coupon.
    with TestClient(app, client=("203.0.113.14", 50006)) as visitor4:
        assert (
            visitor4.get(
                f"/r/{referrer.referral_code}",
                follow_redirects=False,
            ).status_code
            == 302
        )
    coupon_count = db_session.scalar(
        select(func.count(Coupon.id)).where(Coupon.code == expected_code)
    )
    assert coupon_count == 1


def test_tracker_js_is_served_and_contains_expected_hooks(client: TestClient) -> None:
    response = client.get("/static/js/tracker.js")
    assert response.status_code == 200
    body = response.text
    for expected_token in (
        "tl_session_id",
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "window.techliveTrack",
        "/api/marketing/events",
        "data-track-product-id",
        "live-room-root",
    ):
        assert expected_token in body
