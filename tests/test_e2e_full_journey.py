"""End-to-end integration test executing the complete 7-step E1 defense scenario."""

from datetime import datetime, timezone
from decimal import Decimal
import json

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.models import (
    Brand,
    LiveReminder,
    LiveSession,
    LiveSessionProduct,
    Order,
    Product,
    SecurityAuditLog,
    User,
    WarrantyPolicy,
)
from app.services import email_service


def _seed_e2e_world(db: Session) -> dict[str, object]:
    now = datetime.now(timezone.utc)
    admin = User(
        full_name="Admin TechLive",
        email="admin_e2e@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="ADMIN",
        referral_code="REF-ADME2E",
    )
    host = User(
        full_name="Host Minh Anh",
        email="host_e2e@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="HOST",
        referral_code="REF-HSTE2E",
    )
    customer = User(
        full_name="Khach Hang E2E",
        email="buyer_e2e@techlive.vn",
        password_hash=hash_password("Password123!"),
        phone="0909555666",
        role="CUSTOMER",
        referral_code="REF-BUYE2E",
    )
    sharer = User(
        full_name="Nguoi Chia Se",
        email="sharer_e2e@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="CUSTOMER",
        referral_code="REF-SHRE2E",
    )
    brand = Brand(name="Apple", slug="apple")
    warranty = WarrantyPolicy(
        name="12 Thang Chinh Hang",
        duration_months=12,
        coverage="Loi nha san xuat",
    )
    db.add_all([admin, host, customer, sharer, brand, warranty])
    db.flush()

    product = Product(
        sku="SKU-E2E-DT01",
        live_code="DT01",
        name="iPhone 16 Pro Max 256GB",
        slug="iphone-16-pro-max-256gb",
        description="Smartphone flagship E2E",
        price=Decimal("32990000"),
        stock_quantity=8,
        category="SMARTPHONE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
        specifications={"chipset": "A18 Pro", "supports_5g": True},
    )
    db.add(product)
    db.flush()

    session = LiveSession(
        host_id=host.id,
        title="Sieu Sale Thang 12 E2E",
        slug="sieu-sale-thang-12-e2e",
        video_url="/static/video/demo-live.mp4",
        status="SCHEDULED",
        scheduled_at=now,
        pinned_product_id=product.id,
    )
    db.add(session)
    db.flush()

    db.add(
        LiveSessionProduct(
            live_session_id=session.id,
            product_id=product.id,
            live_price=Decimal("29990000"),
            live_quota=5,
            sold_in_live=0,
        )
    )
    db.commit()
    return {
        "admin": admin,
        "host": host,
        "customer": customer,
        "sharer": sharer,
        "product": product,
        "session": session,
    }


def test_complete_e2e_spec_defense_journey(
    client: TestClient, db_session: Session, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        email_service, "DEFAULT_OUTBOX_LOG", tmp_path / "email_outbox.log"
    )
    fx = _seed_e2e_world(db_session)
    admin: User = fx["admin"]  # type: ignore[assignment]
    host: User = fx["host"]  # type: ignore[assignment]
    customer: User = fx["customer"]  # type: ignore[assignment]
    sharer: User = fx["sharer"]  # type: ignore[assignment]
    product: Product = fx["product"]  # type: ignore[assignment]
    session: LiveSession = fx["session"]  # type: ignore[assignment]

    # Step 1: Technical SEO & JSON-LD schema verification
    assert client.get("/robots.txt").status_code == 200
    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert product.slug in sitemap.text
    assert session.slug in sitemap.text

    p_detail = client.get(f"/san-pham/{product.slug}")
    assert p_detail.status_code == 200
    assert "application/ld+json" in p_detail.text
    assert '"@type": "Product"' in p_detail.text
    assert '"@type": "BreadcrumbList"' in p_detail.text

    # Step 2: Live Landing UTM + Email Reminder + Tracker Event
    rem_res = client.post(
        f"/api/live/{session.id}/reminders",
        json={
            "email": "reminder_fan@techlive.vn",
            "utm_source": "tiktok",
            "utm_campaign": "flash_sale_thang12",
        },
    )
    assert rem_res.status_code == 201
    evt_res = client.post(
        "/api/marketing/events",
        json={
            "session_id": "sess_e2e_001",
            "event_type": "join_live",
            "target_id": str(session.id),
            "utm_source": "tiktok",
            "device_type": "mobile",
        },
    )
    assert evt_res.status_code == 201

    # Step 3: Referral anti-fraud & 3-click 100k VND voucher unlock
    for ip in ("14.161.10.1", "14.161.10.2", "14.161.10.3"):
        r = client.get(
            f"/r/{sharer.referral_code}",
            params={"session_id": session.id},
            headers={"x-forwarded-for": ip},
            follow_redirects=False,
        )
        assert r.status_code == 302
    # Duplicate IP click flagged as fraud
    r_dup = client.get(
        f"/r/{sharer.referral_code}",
        params={"session_id": session.id},
        headers={"x-forwarded-for": "14.161.10.1"},
        follow_redirects=False,
    )
    assert r_dup.status_code == 302

    sharer_token = create_access_token(sharer.id, sharer.role)
    client.cookies.set("access_token", sharer_token)
    ref_status = client.get("/api/marketing/referral/me", params={"session_id": session.id})
    assert ref_status.status_code == 200
    assert ref_status.json()["valid_clicks"] == 3
    assert ref_status.json()["invalid_clicks"] == 1
    assert ref_status.json()["reward_coupon_code"] == f"REF100K-{sharer.id}"

    # Step 4: Host starts Live (triggers email reminders) + pins product + creates 5m Flash Voucher
    host_token = create_access_token(host.id, host.role)
    client.cookies.set("access_token", host_token)
    assert client.post(f"/api/live/{session.id}/start").status_code == 200
    assert (
        client.post(
            f"/api/live/{session.id}/pin-product", json={"product_id": product.id}
        ).status_code
        == 200
    )
    fv_res = client.post(
        f"/api/live/{session.id}/flash-voucher",
        json={"discount_type": "PERCENT", "discount_value": 10, "usage_limit": 20},
    )
    assert fv_res.status_code == 201
    flash_code = fv_res.json()["code"]

    db_session.expire_all()
    reminder = db_session.scalar(
        select(LiveReminder).where(LiveReminder.email == "reminder_fan@techlive.vn")
    )
    assert reminder is not None and reminder.is_notified is True

    # Step 5: Customer joins Live room with tiktok UTM, comments #MUA DT01 1 -> draft order created
    cust_token = create_access_token(customer.id, customer.role)
    client.cookies.set("access_token", cust_token)
    client.cookies.set("utm_source", "tiktok")
    client.cookies.set("utm_campaign", "flash_sale_thang12")

    with client.websocket_connect(f"/ws/live/{session.id}") as ws:
        assert ws.receive_json()["type"] == "ccv_update"
        ws.send_json({"type": "chat_comment", "content": "#MUA DT01 1"})
        msgs = {m["type"]: m for m in [ws.receive_json() for _ in range(4)]}
    assert "order_draft_created" in msgs
    order_code = msgs["order_draft_created"]["order_code"]

    # Step 6: Apply Flash Voucher, estimate shipping offline, test HMAC fail + VietQR confirm, PDF + QR verify
    applied = client.post(
        f"/api/orders/{order_code}/apply-coupon", json={"code": flash_code}
    )
    assert applied.status_code == 200
    assert Decimal(applied.json()["discount_amount"]) > Decimal("0")

    ship = client.post(
        "/api/shipping/estimate",
        json={"lat": 10.7769, "lng": 106.7009, "subtotal_amount": 300000, "use_osrm": False},
    )
    assert ship.status_code == 200
    assert ship.json()["source"] == "haversine_fallback"
    assert ship.json()["shipping_fee"] == 25000

    qr = client.post("/api/payments/vietqr/create", json={"order_code": order_code}).json()
    bad_confirm = client.post(
        "/api/payments/vietqr/confirm-sandbox",
        json={
            "order_code": order_code,
            "transaction_ref": qr["transaction_ref"],
            "amount": qr["amount"],
            "signature": "invalid_signature_e2e",
        },
    )
    assert bad_confirm.status_code == 400

    ok_confirm = client.post(
        "/api/payments/vietqr/confirm-sandbox",
        json={
            "order_code": order_code,
            "transaction_ref": qr["transaction_ref"],
            "amount": qr["amount"],
            "signature": qr["sandbox_signature"],
        },
    )
    assert ok_confirm.status_code == 200
    assert ok_confirm.json()["order_status"] == "CONFIRMED"
    invoice_hash = ok_confirm.json()["invoice_hash"]
    assert invoice_hash

    pdf_res = client.get(f"/api/orders/{order_code}/invoice.pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-")

    verify_ok = client.get(
        f"/xac-thuc-hoa-don/{order_code}", params={"hash": invoice_hash}
    )
    assert verify_ok.status_code == 200
    assert "HÓA ĐƠN HỢP LỆ" in verify_ok.text

    verify_bad = client.get(
        f"/xac-thuc-hoa-don/{order_code}", params={"hash": "wronghash"}
    )
    assert verify_bad.status_code == 200
    assert "CHỨNG TỪ KHÔNG HỢP LỆ" in verify_bad.text

    # Step 7: Admin BI Dashboard + Admin Management Consoles reflect everything
    admin_token = create_access_token(admin.id, admin.role)
    client.cookies.set("access_token", admin_token)

    assert client.get("/admin/dashboard").status_code == 200
    assert client.get("/admin/products").status_code == 200
    assert client.get("/admin/orders").status_code == 200

    overview = client.get("/api/dashboard/overview", params={"utm_source": "tiktok"})
    assert overview.status_code == 200
    assert overview.json()["live_orders"] == 1
    assert overview.json()["total_revenue"] > 0

    sec = client.get("/api/dashboard/security-monitor")
    assert sec.status_code == 200
    assert sec.json()["summary"]["payment_checksum_fail"] >= 1
    assert sec.json()["summary"]["spam_and_invalid_referrals"] >= 1

    drill = client.get("/api/dashboard/drilldown", params={"utm_source": "tiktok"})
    assert drill.status_code == 200
    assert any(o["order_code"] == order_code for o in drill.json()["orders"])

    shipped = client.patch(
        f"/api/orders/{order_code}/status", json={"status": "SHIPPING"}
    )
    assert shipped.status_code == 200
    assert shipped.json()["status"] == "SHIPPING"
