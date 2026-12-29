"""TDD tests for Host REST APIs, 5-min Flash Voucher, and WebSocket Live Room."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.core.websocket_manager import comment_rate_limiter
from app.models import (
    Brand,
    Coupon,
    LiveSession,
    LiveSessionProduct,
    Product,
    SecurityAuditLog,
    User,
    WarrantyPolicy,
)


def _seed_live_room(db: Session, *, status_val: str = "SCHEDULED") -> dict[str, object]:
    comment_rate_limiter.reset()
    now = datetime.now(timezone.utc)
    host = User(
        full_name="Host Minh Anh",
        email="host_ws@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="HOST",
        referral_code="REF-HOSTWS1",
    )
    customer = User(
        full_name="Khach Hang A",
        email="cust_ws@techlive.vn",
        password_hash=hash_password("Password123!"),
        phone="0901234567",
        role="CUSTOMER",
        referral_code="REF-CUSTWS1",
    )
    brand = Brand(name="Apple", slug="apple")
    warranty = WarrantyPolicy(
        name="12M Official", duration_months=12, coverage="Hardware"
    )
    db.add_all([host, customer, brand, warranty])
    db.flush()

    p1 = Product(
        sku="SKU-WS-DT01",
        live_code="DT01",
        name="iPhone 16 Pro Max 256GB",
        slug="iphone-16-pro-max-256gb",
        price=Decimal("32990000"),
        stock_quantity=10,
        category="SMARTPHONE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
    )
    p2 = Product(
        sku="SKU-WS-TN01",
        live_code="TN01",
        name="AirPods 4 ANC",
        slug="airpods-4-anc",
        price=Decimal("4490000"),
        stock_quantity=15,
        category="EARPHONE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
    )
    db.add_all([p1, p2])
    db.flush()

    session = LiveSession(
        host_id=host.id,
        title="Sieu Sale Cong Nghe",
        slug="sieu-sale-cong-nghe",
        video_url="/static/video/demo-live.mp4",
        status=status_val,
        scheduled_at=now,
        started_at=now if status_val == "LIVE" else None,
        pinned_product_id=p1.id,
    )
    db.add(session)
    db.flush()

    db.add_all(
        [
            LiveSessionProduct(
                live_session_id=session.id,
                product_id=p1.id,
                live_price=Decimal("29990000"),
                live_quota=5,
                sold_in_live=0,
            ),
            LiveSessionProduct(
                live_session_id=session.id,
                product_id=p2.id,
                live_price=Decimal("3990000"),
                live_quota=10,
                sold_in_live=0,
            ),
        ]
    )
    db.commit()
    return {
        "host": host,
        "customer": customer,
        "p1": p1,
        "p2": p2,
        "session": session,
    }


def test_host_control_endpoints_enforce_rbac_and_lifecycle(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_live_room(db_session, status_val="SCHEDULED")
    session: LiveSession = fx["session"]  # type: ignore[assignment]
    p2: Product = fx["p2"]  # type: ignore[assignment]

    # Customer cannot control Live session (403)
    client.post(
        "/api/auth/login",
        json={"email": "cust_ws@techlive.vn", "password": "Password123!"},
    )
    assert client.post(f"/api/live/{session.id}/start").status_code == 403
    assert (
        client.post(
            f"/api/live/{session.id}/pin-product", json={"product_id": p2.id}
        ).status_code
        == 403
    )
    assert client.post(f"/api/live/{session.id}/flash-voucher", json={}).status_code == 403

    # Host starts session -> pins p2 -> creates 5-min Flash Voucher -> ends session
    client.post(
        "/api/auth/login",
        json={"email": "host_ws@techlive.vn", "password": "Password123!"},
    )
    started = client.post(f"/api/live/{session.id}/start")
    assert started.status_code == 200
    assert started.json()["status"] == "LIVE"
    assert started.json()["started_at"] is not None

    pinned = client.post(
        f"/api/live/{session.id}/pin-product", json={"product_id": p2.id}
    )
    assert pinned.status_code == 200
    assert pinned.json()["pinned_product_id"] == p2.id

    voucher_res = client.post(
        f"/api/live/{session.id}/flash-voucher",
        json={"discount_type": "PERCENT", "discount_value": 15, "usage_limit": 20},
    )
    assert voucher_res.status_code == 201
    v_data = voucher_res.json()
    assert v_data["code"].startswith("LIVE5P-")
    assert v_data["voucher_type"] == "FLASH_LIVE"
    start_dt = datetime.fromisoformat(v_data["start_at"].replace("Z", "+00:00"))
    end_dt = datetime.fromisoformat(v_data["end_at"].replace("Z", "+00:00"))
    assert abs((end_dt - start_dt) - timedelta(minutes=5)) < timedelta(seconds=2)

    ended = client.post(f"/api/live/{session.id}/end")
    assert ended.status_code == 200
    assert ended.json()["status"] == "ENDED"


def test_ws_anonymous_viewer_receives_ccv_but_cannot_send_comment(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_live_room(db_session, status_val="LIVE")
    session: LiveSession = fx["session"]  # type: ignore[assignment]

    with client.websocket_connect(f"/ws/live/{session.id}") as ws:
        ccv_msg = ws.receive_json()
        assert ccv_msg["type"] == "ccv_update"
        assert ccv_msg["ccv"] >= 1

        ws.send_json({"type": "chat_comment", "content": "#MUA DT01 1"})
        err = ws.receive_json()
        assert err["type"] == "order_error"


def test_ws_authenticated_mua_comment_broadcasts_and_unicasts_order_draft(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_live_room(db_session, status_val="LIVE")
    session: LiveSession = fx["session"]  # type: ignore[assignment]
    customer: User = fx["customer"]  # type: ignore[assignment]
    p1: Product = fx["p1"]  # type: ignore[assignment]

    token = create_access_token(customer.id, customer.role)
    client.cookies.set("access_token", token)
    with client.websocket_connect(f"/ws/live/{session.id}") as ws:
        # Initial ccv_update on join
        first = ws.receive_json()
        assert first["type"] == "ccv_update"

        ws.send_json({"type": "chat_comment", "content": "#MUA DT01 1"})

        received: dict[str, dict] = {}
        for _ in range(4):
            msg = ws.receive_json()
            received[msg["type"]] = msg

        assert "new_comment" in received
        assert received["new_comment"]["is_order_syntax"] is True
        assert "stock_updated" in received
        assert received["stock_updated"]["product_id"] == p1.id
        assert received["stock_updated"]["stock_quantity"] == 9
        assert "order_draft_created" in received
        assert received["order_draft_created"]["order_code"].startswith("ORD-")
        assert int(received["order_draft_created"]["amount"]) == 29990000
        assert "ccv_update" in received


def test_ws_receives_product_pinned_and_flash_voucher_broadcasts(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_live_room(db_session, status_val="LIVE")
    session: LiveSession = fx["session"]  # type: ignore[assignment]
    p2: Product = fx["p2"]  # type: ignore[assignment]

    client.post(
        "/api/auth/login",
        json={"email": "host_ws@techlive.vn", "password": "Password123!"},
    )

    with client.websocket_connect(f"/ws/live/{session.id}") as ws:
        assert ws.receive_json()["type"] == "ccv_update"

        assert (
            client.post(
                f"/api/live/{session.id}/pin-product", json={"product_id": p2.id}
            ).status_code
            == 200
        )
        pin_evt = ws.receive_json()
        assert pin_evt["type"] == "product_pinned"
        assert pin_evt["product"]["live_code"] == "TN01"

        assert (
            client.post(
                f"/api/live/{session.id}/flash-voucher",
                json={"discount_type": "PERCENT", "discount_value": 15},
            ).status_code
            == 201
        )
        voucher_evt = ws.receive_json()
        assert voucher_evt["type"] == "flash_voucher"
        assert voucher_evt["code"].startswith("LIVE5P-")


def test_ws_rate_limits_rapid_comment_spam_and_logs_audit_event(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_live_room(db_session, status_val="LIVE")
    session: LiveSession = fx["session"]  # type: ignore[assignment]
    customer: User = fx["customer"]  # type: ignore[assignment]

    token = create_access_token(customer.id, customer.role)
    client.cookies.set("access_token", token)
    with client.websocket_connect(f"/ws/live/{session.id}") as ws:
        assert ws.receive_json()["type"] == "ccv_update"

        # 5 normal comments allowed
        for idx in range(5):
            ws.send_json({"type": "chat_comment", "content": f"Hello {idx}"})
            msg = ws.receive_json()
            assert msg["type"] == "new_comment"

        # 6th within 10s must be blocked with order_error + audit log
        ws.send_json({"type": "chat_comment", "content": "Spam 6"})
        blocked = ws.receive_json()
        assert blocked["type"] == "order_error"

    audit = db_session.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.event_category == "RATE_LIMIT_HIT",
            SecurityAuditLog.user_id == customer.id,
        )
    )
    assert audit is not None


def test_live_ssr_pages_and_host_console_rbac(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_live_room(db_session, status_val="LIVE")
    session: LiveSession = fx["session"]  # type: ignore[assignment]

    schedule = client.get("/live")
    assert schedule.status_code == 200
    assert "Sieu Sale Cong Nghe" in schedule.text

    room = client.get(f"/live/{session.slug}")
    assert room.status_code == 200
    assert "DT01" in room.text
    assert "/static/js/live.js" in room.text

    # Unauthenticated -> redirects to login
    assert (
        client.get(f"/host/live/{session.id}", follow_redirects=False).status_code
        == 303
    )

    # Customer -> 403 Forbidden
    client.post(
        "/api/auth/login",
        json={"email": "cust_ws@techlive.vn", "password": "Password123!"},
    )
    assert client.get(f"/host/live/{session.id}").status_code == 403

    # Host -> 200 OK
    client.post(
        "/api/auth/login",
        json={"email": "host_ws@techlive.vn", "password": "Password123!"},
    )
    console = client.get(f"/host/live/{session.id}")
    assert console.status_code == 200
    assert "Sieu Sale Cong Nghe" in console.text


def test_ws_ccv_excludes_host_deduplicates_tabs_and_drops_on_disconnect(
    client: TestClient, db_session: Session
) -> None:
    from app.core.websocket_manager import live_room_manager

    fx = _seed_live_room(db_session, status_val="LIVE")
    session: LiveSession = fx["session"]  # type: ignore[assignment]
    host: User = fx["host"]  # type: ignore[assignment]
    customer: User = fx["customer"]  # type: ignore[assignment]

    host_token = create_access_token(host.id, host.role)
    cust_token = create_access_token(customer.id, customer.role)

    # Host joining own room must not inflate viewer CCV (stays 0)
    client.cookies.set("access_token", host_token)
    with client.websocket_connect(f"/ws/live/{session.id}") as host_ws:
        evt_host_join = host_ws.receive_json()
        assert evt_host_join["type"] == "ccv_update"
        assert evt_host_join["ccv"] == 0

        # Customer opens Tab 1 -> CCV becomes 1
        client.cookies.set("access_token", cust_token)
        with client.websocket_connect(f"/ws/live/{session.id}") as cust_ws1:
            assert cust_ws1.receive_json()["ccv"] == 1
            assert host_ws.receive_json()["ccv"] == 1

            # Same customer opens Tab 2 -> deduplicated, CCV stays 1
            with client.websocket_connect(f"/ws/live/{session.id}") as cust_ws2:
                assert cust_ws2.receive_json()["ccv"] == 1
                assert host_ws.receive_json()["ccv"] == 1
                assert cust_ws1.receive_json()["ccv"] == 1
                assert live_room_manager.get_ccv(session.id) == 1

            # Tab 2 closed -> Tab 1 still open, CCV stays 1 (no spurious drop)
            assert live_room_manager.get_ccv(session.id) == 1

        # Tab 1 closed -> CCV drops cleanly back to 0 and Host receives update
        assert host_ws.receive_json()["ccv"] == 0
        assert live_room_manager.get_ccv(session.id) == 0

    # After Host also leaves, room is completely empty
    assert live_room_manager.get_ccv(session.id) == 0


def test_active_flash_voucher_returns_newest_triggered_voucher_first(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_live_room(db_session, status_val="LIVE")
    session: LiveSession = fx["session"]  # type: ignore[assignment]
    now = datetime.now(timezone.utc)

    # Seed an older long-lived demo voucher (ends in 30 days)
    db_session.add(
        Coupon(
            code="LIVE5P-OLD",
            discount_type="PERCENT",
            discount_value=Decimal("10"),
            min_order_amount=Decimal("500000"),
            start_at=now - timedelta(days=1),
            end_at=now + timedelta(days=30),
            usage_limit=100,
            voucher_type="FLASH_LIVE",
            live_session_id=session.id,
            is_active=True,
        )
    )
    db_session.commit()

    # Host triggers a fresh 5-minute Flash Voucher
    client.post(
        "/api/auth/login",
        json={"email": "host_ws@techlive.vn", "password": "Password123!"},
    )
    created = client.post(
        f"/api/live/{session.id}/flash-voucher",
        json={"discount_type": "PERCENT", "discount_value": 15, "usage_limit": 20},
    )
    assert created.status_code == 201
    newest_code = created.json()["code"]

    detail = client.get(f"/api/live/{session.id}")
    assert detail.status_code == 200
    assert detail.json()["active_flash_voucher"]["code"] == newest_code


def test_live_room_renders_video_player_and_supports_instant_vietqr_payment(
    client: TestClient, db_session: Session
) -> None:
    fx = _seed_live_room(db_session, status_val="LIVE")
    session: LiveSession = fx["session"]  # type: ignore[assignment]
    customer: User = fx["customer"]  # type: ignore[assignment]

    # Legacy .mp4 placeholder URL maps cleanly to local WebM demo video asset
    room_res = client.get(f"/live/{session.slug}")
    assert room_res.status_code == 200
    assert 'id="live-stream-video"' in room_res.text
    assert "/static/video/demo-live.webm" in room_res.text
    assert 'id="btn-modal-vietqr-confirm"' in room_res.text

    video_res = client.get("/static/video/demo-live.webm")
    assert video_res.status_code == 200
    assert len(video_res.content) > 10_000

    # YouTube URLs render an embedded iframe player
    session.video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    db_session.commit()
    yt_res = client.get(f"/live/{session.slug}")
    assert yt_res.status_code == 200
    assert 'id="live-stream-iframe"' in yt_res.text
    assert "https://www.youtube.com/embed/dQw4w9WgXcQ" in yt_res.text

    # Customer places a #MUA draft order and completes VietQR HMAC payment right from the live modal flow
    token = create_access_token(customer.id, customer.role)
    client.cookies.set("access_token", token)
    with client.websocket_connect(f"/ws/live/{session.id}") as ws:
        assert ws.receive_json()["type"] == "ccv_update"
        ws.send_json({"type": "chat_comment", "content": "#MUA DT01 1"})
        received: dict[str, dict] = {}
        for _ in range(4):
            msg = ws.receive_json()
            received[msg["type"]] = msg
        order_code = received["order_draft_created"]["order_code"]

    qr_res = client.post("/api/payments/vietqr/create", json={"order_code": order_code})
    assert qr_res.status_code == 200
    qr_data = qr_res.json()

    confirm_res = client.post(
        "/api/payments/vietqr/confirm-sandbox",
        json={
            "order_code": order_code,
            "transaction_ref": qr_data["transaction_ref"],
            "amount": qr_data["amount"],
            "signature": qr_data["sandbox_signature"],
        },
    )
    assert confirm_res.status_code == 200
    confirm_data = confirm_res.json()
    assert confirm_data["order_status"] == "CONFIRMED"
    assert confirm_data["payment_status"] == "SUCCESS"
    assert confirm_data["invoice_hash"]
