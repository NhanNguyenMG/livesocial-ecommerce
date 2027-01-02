"""Unit and integration tests for Sprint 3 shipping, email reminders, and security hardening."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path

import aiosmtplib
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.core.security_hardening import (
    api_rate_limiter,
    check_and_log_suspicious_cancel,
    generate_csrf_token,
    verify_csrf_token,
)
from app.main import app
from app.models import LiveReminder, LiveSession, Order, SecurityAuditLog, User
from app.routers import shipping
from app.services import email_service, shipping_service


@pytest.fixture(autouse=True)
def _ensure_shipping_router_mounted() -> None:
    """Mount shipping router if app/main.py has not wired it yet."""
    registered_paths = {getattr(route, "path", None) for route in app.routes}
    if "/api/shipping/estimate" not in registered_paths:
        app.include_router(shipping.router)


def _create_user(db: Session, email: str, referral_code: str, role: str = "CUSTOMER") -> User:
    user = User(
        full_name="Test User",
        email=email,
        password_hash=hash_password("Password123!"),
        role=role,
        referral_code=referral_code,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _create_live_session(db: Session, host_id: int, slug: str) -> LiveSession:
    session = LiveSession(
        host_id=host_id,
        title="TechLive Flash Deals",
        slug=slug,
        video_url="https://example.com/live.m3u8",
        status="SCHEDULED",
        scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def test_calculate_tiered_fee_all_tiers_and_free_shipping() -> None:
    # Tier 1: <= 5 km -> 15,000
    assert shipping_service.calculate_tiered_fee(0.0, Decimal("200000")) == (
        Decimal("15000"),
        False,
    )
    assert shipping_service.calculate_tiered_fee(5.0, Decimal("4999999")) == (
        Decimal("15000"),
        False,
    )

    # Tier 2: (5, 20] km -> 25,000
    assert shipping_service.calculate_tiered_fee(5.01, Decimal("200000")) == (
        Decimal("25000"),
        False,
    )
    assert shipping_service.calculate_tiered_fee(20.0, Decimal("200000")) == (
        Decimal("25000"),
        False,
    )

    # Tier 3: (20, 100] km -> 35,000
    assert shipping_service.calculate_tiered_fee(20.01, Decimal("200000")) == (
        Decimal("35000"),
        False,
    )
    assert shipping_service.calculate_tiered_fee(100.0, Decimal("200000")) == (
        Decimal("35000"),
        False,
    )

    # Tier 4: > 100 km -> 45,000
    assert shipping_service.calculate_tiered_fee(100.01, Decimal("200000")) == (
        Decimal("45000"),
        False,
    )
    assert shipping_service.calculate_tiered_fee(500.0, Decimal("200000")) == (
        Decimal("45000"),
        False,
    )

    # Free shipping at >= 5,000,000 VND regardless of distance
    assert shipping_service.calculate_tiered_fee(500.0, Decimal("5000000")) == (
        Decimal("0"),
        True,
    )
    assert shipping_service.calculate_tiered_fee(3.0, Decimal("12000000")) == (
        Decimal("0"),
        True,
    )


def test_haversine_road_km_accuracy() -> None:
    assert (
        shipping_service.haversine_road_km(
            shipping_service.WAREHOUSE_LAT,
            shipping_service.WAREHOUSE_LNG,
            shipping_service.WAREHOUSE_LAT,
            shipping_service.WAREHOUSE_LNG,
        )
        == 0.0
    )

    # District 1, Ho Chi Minh City (~11.3 km straight-line -> ~14.1 km with 1.25 factor)
    road_km = shipping_service.haversine_road_km(
        shipping_service.WAREHOUSE_LAT,
        shipping_service.WAREHOUSE_LNG,
        10.7769,
        106.7009,
    )
    assert 12.0 <= road_km <= 16.0


def test_estimate_shipping_osrm_success(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_calls: list[tuple[str, float]] = []

    class _FakeResponse:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {"code": "Ok", "routes": [{"distance": 12450.0}]}

    def _fake_get(url: str, timeout: float = 0.0) -> _FakeResponse:
        captured_calls.append((url, timeout))
        return _FakeResponse()

    monkeypatch.setattr(httpx, "get", _fake_get)

    result = shipping_service.estimate_shipping(
        10.7769, 106.7009, Decimal("1200000"), use_osrm=True
    )

    assert len(captured_calls) == 1
    expected_url = (
        f"https://router.project-osrm.org/route/v1/driving/"
        f"{shipping_service.WAREHOUSE_LNG},{shipping_service.WAREHOUSE_LAT};"
        f"106.7009,10.7769?overview=false"
    )
    assert captured_calls[0] == (expected_url, 3.0)
    assert result == {
        "distance_km": 12.45,
        "shipping_fee": 25000,
        "free_shipping": False,
        "source": "osrm",
        "warehouse_lat": shipping_service.WAREHOUSE_LAT,
        "warehouse_lng": shipping_service.WAREHOUSE_LNG,
    }


def test_estimate_shipping_falls_back_to_haversine_on_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dest_lat, dest_lng = 10.7769, 106.7009
    expected_km = shipping_service.haversine_road_km(
        shipping_service.WAREHOUSE_LAT,
        shipping_service.WAREHOUSE_LNG,
        dest_lat,
        dest_lng,
    )

    def _raise_timeout(url: str, timeout: float = 0.0) -> object:
        raise httpx.TimeoutException("OSRM timed out")

    monkeypatch.setattr(httpx, "get", _raise_timeout)
    timeout_res = shipping_service.estimate_shipping(
        dest_lat, dest_lng, Decimal("300000"), use_osrm=True
    )
    assert timeout_res["source"] == "haversine_fallback"
    assert timeout_res["distance_km"] == expected_km
    assert timeout_res["shipping_fee"] == 25000

    class _BadJsonResponse:
        status_code = 200

        def json(self) -> object:
            raise ValueError("Invalid JSON")

    monkeypatch.setattr(httpx, "get", lambda url, timeout=0.0: _BadJsonResponse())
    bad_json_res = shipping_service.estimate_shipping(
        dest_lat, dest_lng, Decimal("300000"), use_osrm=True
    )
    assert bad_json_res["source"] == "haversine_fallback"
    assert bad_json_res["distance_km"] == expected_km

    class _ServerErrorResponse:
        status_code = 502

        def json(self) -> dict[str, object]:
            return {"code": "Error"}

    monkeypatch.setattr(httpx, "get", lambda url, timeout=0.0: _ServerErrorResponse())
    err_res = shipping_service.estimate_shipping(
        dest_lat, dest_lng, Decimal("5500000"), use_osrm=True
    )
    assert err_res["source"] == "haversine_fallback"
    assert err_res["shipping_fee"] == 0
    assert err_res["free_shipping"] is True


def test_shipping_estimate_endpoint_returns_http_200(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _FakeResponse:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {"code": "Ok", "routes": [{"distance": 4200.0}]}

    monkeypatch.setattr(httpx, "get", lambda url, timeout=0.0: _FakeResponse())

    resp = client.post(
        "/api/shipping/estimate",
        json={"lat": 10.86, "lng": 106.78, "subtotal_amount": 350000, "use_osrm": True},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["distance_km"] == 4.2
    assert body["shipping_fee"] == 15000
    assert body["free_shipping"] is False
    assert body["source"] == "osrm"
    assert body["warehouse_lat"] == shipping_service.WAREHOUSE_LAT
    assert body["warehouse_lng"] == shipping_service.WAREHOUSE_LNG

    free_resp = client.post(
        "/api/shipping/estimate",
        json={
            "lat": 21.0285,
            "lng": 105.8542,
            "subtotal_amount": 5000000,
            "use_osrm": False,
        },
    )
    assert free_resp.status_code == 200
    free_body = free_resp.json()
    assert free_body["shipping_fee"] == 0
    assert free_body["free_shipping"] is True
    assert free_body["source"] == "haversine_fallback"


async def test_send_email_async_smtp_and_outbox_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    outbox = tmp_path / "nested" / "outbox.log"

    # Empty credentials -> local outbox log
    monkeypatch.setattr(settings, "smtp_user", "")
    monkeypatch.setattr(settings, "smtp_password", "")
    logged_res = await email_service.send_email_async(
        "viewer@techlive.vn", "Test Subject", "Test Body", outbox_path=outbox
    )
    assert logged_res == {"status": "logged", "to": "viewer@techlive.vn"}
    assert outbox.exists()
    lines = outbox.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["to"] == "viewer@techlive.vn"
    assert entry["subject"] == "Test Subject"
    assert entry["body"] == "Test Body"
    assert entry["mode"] == "local_log"
    assert "timestamp" in entry

    # Valid credentials + SMTP send success
    monkeypatch.setattr(settings, "smtp_user", "bot@techlive.vn")
    monkeypatch.setattr(settings, "smtp_password", "app-secret")

    async def _fake_send_ok(*args: object, **kwargs: object) -> tuple[dict[str, object], str]:
        return ({}, "250 OK")

    monkeypatch.setattr(aiosmtplib, "send", _fake_send_ok)
    sent_res = await email_service.send_email_async(
        "viewer2@techlive.vn", "SMTP OK", "Delivered", outbox_path=outbox
    )
    assert sent_res == {"status": "sent", "to": "viewer2@techlive.vn"}
    assert len(outbox.read_text(encoding="utf-8").strip().splitlines()) == 1

    # Valid credentials + SMTP failure -> fallback to local outbox log
    async def _fake_send_fail(*args: object, **kwargs: object) -> None:
        raise aiosmtplib.SMTPException("Connection refused")

    monkeypatch.setattr(aiosmtplib, "send", _fake_send_fail)
    fallback_res = await email_service.send_email_async(
        "viewer3@techlive.vn", "SMTP Down", "Fallback body", outbox_path=outbox
    )
    assert fallback_res == {"status": "logged", "to": "viewer3@techlive.vn"}
    assert len(outbox.read_text(encoding="utf-8").strip().splitlines()) == 2


async def test_send_email_sync_inside_running_event_loop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(settings, "smtp_user", "")
    monkeypatch.setattr(settings, "smtp_password", "")
    outbox = tmp_path / "loop_outbox.log"

    res = email_service.send_email_sync(
        "loop@techlive.vn", "Loop Test", "Called inside event loop", outbox_path=outbox
    )
    assert res == {"status": "logged", "to": "loop@techlive.vn"}
    assert outbox.exists()


def test_notify_live_reminders_writes_outbox_and_is_idempotent(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(settings, "smtp_user", "")
    monkeypatch.setattr(settings, "smtp_password", "")

    host = _create_user(db_session, "host@techlive.vn", "REF-HOST01", role="HOST")
    live_one = _create_live_session(db_session, host.id, "flash-sale-live")
    live_two = _create_live_session(db_session, host.id, "other-live")

    r1 = LiveReminder(
        live_session_id=live_one.id,
        email="alice@techlive.vn",
        is_notified=False,
    )
    r2 = LiveReminder(
        live_session_id=live_one.id,
        email="bob@techlive.vn",
        is_notified=False,
    )
    r_already = LiveReminder(
        live_session_id=live_one.id,
        email="already@techlive.vn",
        is_notified=True,
        notified_at=datetime.now(timezone.utc) - timedelta(minutes=10),
    )
    r_other = LiveReminder(
        live_session_id=live_two.id,
        email="other@techlive.vn",
        is_notified=False,
    )
    db_session.add_all([r1, r2, r_already, r_other])
    db_session.commit()

    outbox = tmp_path / "reminders.log"
    first_count = email_service.notify_live_reminders(
        db_session, live_one, "https://techlive.vn/", outbox_path=outbox
    )
    assert first_count == 2

    lines = outbox.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    entries = [json.loads(line) for line in lines]
    assert [entry["to"] for entry in entries] == [
        "alice@techlive.vn",
        "bob@techlive.vn",
    ]
    for entry in entries:
        assert "https://techlive.vn/live/flash-sale-live" in entry["body"]
        assert entry["mode"] == "local_log"

    db_session.expire_all()
    refreshed_r1 = db_session.scalar(select(LiveReminder).where(LiveReminder.id == r1.id))
    refreshed_r2 = db_session.scalar(select(LiveReminder).where(LiveReminder.id == r2.id))
    refreshed_other = db_session.scalar(
        select(LiveReminder).where(LiveReminder.id == r_other.id)
    )
    assert refreshed_r1 is not None and refreshed_r1.is_notified is True
    assert refreshed_r1.notified_at is not None
    assert refreshed_r2 is not None and refreshed_r2.is_notified is True
    assert refreshed_r2.notified_at is not None
    assert refreshed_other is not None and refreshed_other.is_notified is False

    # Second run must be idempotent
    second_count = email_service.notify_live_reminders(
        db_session, live_one, "https://techlive.vn/", outbox_path=outbox
    )
    assert second_count == 0
    assert len(outbox.read_text(encoding="utf-8").strip().splitlines()) == 2


def test_csrf_tokens_and_api_rate_limiter() -> None:
    token_a = generate_csrf_token()
    token_b = generate_csrf_token()
    assert len(token_a) >= 32
    assert token_a != token_b

    assert verify_csrf_token(token_a, token_a) is True
    assert verify_csrf_token(token_a, token_b) is False
    assert verify_csrf_token(token_a, f"{token_a}x") is False
    assert verify_csrf_token(None, token_a) is False
    assert verify_csrf_token(token_a, None) is False
    assert verify_csrf_token("", "") is False
    assert verify_csrf_token("", token_a) is False
    assert verify_csrf_token(token_a, "") is False

    assert api_rate_limiter.max_requests == 30
    assert api_rate_limiter.window_seconds == 60
    api_rate_limiter.reset()
    try:
        for _ in range(30):
            assert api_rate_limiter.allow("ip:127.0.0.1", now=100.0) is True
        assert api_rate_limiter.allow("ip:127.0.0.1", now=100.5) is False
        assert api_rate_limiter.allow("ip:127.0.0.1", now=161.0) is True
    finally:
        api_rate_limiter.reset()


def test_check_and_log_suspicious_cancel_triggers_on_fourth_live_cancel(
    db_session: Session,
) -> None:
    user = _create_user(db_session, "canceller@techlive.vn", "REF-CANC01")
    now = datetime.now(timezone.utc)

    def _add_order(
        code: str,
        *,
        source: str = "LIVE",
        status: str = "CANCELLED",
        updated_at: datetime | None = None,
    ) -> None:
        order = Order(
            order_code=code,
            user_id=user.id,
            receiver_name="Test Buyer",
            receiver_phone="0901122334",
            shipping_address_text="01 Vo Van Ngan, Thu Duc",
            shipping_province="TP. Ho Chi Minh",
            subtotal_amount=Decimal("500000"),
            discount_amount=Decimal("0"),
            shipping_fee=Decimal("25000"),
            total_amount=Decimal("525000"),
            status=status,
            order_source=source,
            updated_at=updated_at or now,
        )
        db_session.add(order)

    # 3 cancelled LIVE orders in 24h + 1 old cancelled LIVE order (>24h) + 1 cancelled WEB order
    _add_order("ORD-LIVE-1")
    _add_order("ORD-LIVE-2")
    _add_order("ORD-LIVE-3")
    _add_order("ORD-LIVE-OLD", updated_at=now - timedelta(hours=25))
    _add_order("ORD-WEB-1", source="WEB")
    _add_order("ORD-LIVE-PENDING", status="PENDING")
    db_session.commit()

    # On 3rd cancelled live order within 24h: must NOT trigger
    assert (
        check_and_log_suspicious_cancel(
            db_session, user_id=user.id, client_ip="203.0.113.10"
        )
        is False
    )
    assert db_session.scalars(select(SecurityAuditLog)).all() == []

    # On 4th cancelled live order within 24h: MUST trigger HIGH SUSPICIOUS_CANCEL log
    _add_order("ORD-LIVE-4")
    db_session.commit()

    assert (
        check_and_log_suspicious_cancel(
            db_session, user_id=user.id, client_ip="203.0.113.10"
        )
        is True
    )
    logs = db_session.scalars(
        select(SecurityAuditLog).where(
            SecurityAuditLog.event_category == "SUSPICIOUS_CANCEL"
        )
    ).all()
    assert len(logs) == 1
    assert logs[0].user_id == user.id
    assert logs[0].ip_address == "203.0.113.10"
    assert logs[0].severity == "HIGH"
    assert logs[0].details == {"cancelled_live_orders_24h": 4}
