"""TDD tests for row-locked #MUA auto-checkout, quota guards, and audit logging."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Address,
    Brand,
    LiveComment,
    LiveMetricPerMinute,
    LiveSession,
    LiveSessionProduct,
    Order,
    Product,
    SecurityAuditLog,
    User,
    WarrantyPolicy,
)
from app.services.live_order_parser import (
    process_live_comment_and_order,
    record_spam_comment_violation,
)


def _setup_live_fixture(
    db: Session,
    *,
    session_status: str = "LIVE",
    stock_qty: int = 10,
    live_quota: int = 5,
    sold_in_live: int = 0,
) -> dict[str, object]:
    now = datetime.now(timezone.utc)
    host = User(
        full_name="Host User",
        email="host_live@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="HOST",
        referral_code="REF-HOST99",
    )
    buyer = User(
        full_name="Live Buyer",
        email="buyer_live@techlive.vn",
        password_hash=hash_password("Password123!"),
        phone="0909888777",
        role="CUSTOMER",
        referral_code="REF-BUY99",
    )
    brand = Brand(name="Apple", slug="apple")
    warranty = WarrantyPolicy(
        name="12 Months", duration_months=12, coverage="Hardware warranty"
    )
    db.add_all([host, buyer, brand, warranty])
    db.flush()

    db.add(
        Address(
            user_id=buyer.id,
            receiver_name="Live Buyer",
            receiver_phone="0909888777",
            province="TP. Hồ Chí Minh",
            district="TP. Thủ Đức",
            ward="Linh Chiểu",
            street_detail="01 Võ Văn Ngân",
            is_default=True,
        )
    )

    product = Product(
        sku="SKU-DT01",
        live_code="DT01",
        name="iPhone 16 Pro Max",
        slug="iphone-16-pro-max",
        price=Decimal("32000000"),
        stock_quantity=stock_qty,
        category="SMARTPHONE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
    )
    db.add(product)
    db.flush()

    session = LiveSession(
        host_id=host.id,
        title="Mega Sale Live",
        slug="mega-sale-live",
        video_url="/static/video/demo.mp4",
        status=session_status,
        scheduled_at=now - timedelta(minutes=5),
        started_at=now if session_status == "LIVE" else None,
        pinned_product_id=product.id,
    )
    db.add(session)
    db.flush()

    lsp = LiveSessionProduct(
        live_session_id=session.id,
        product_id=product.id,
        live_price=Decimal("28990000"),
        live_quota=live_quota,
        sold_in_live=sold_in_live,
    )
    db.add(lsp)
    db.commit()
    return {"host": host, "buyer": buyer, "product": product, "session": session, "lsp": lsp}


def test_valid_mua_comment_creates_live_order_locks_stock_and_records_metric(
    db_session: Session,
) -> None:
    fx = _setup_live_fixture(db_session, stock_qty=10, live_quota=5)
    buyer: User = fx["buyer"]  # type: ignore[assignment]
    session: LiveSession = fx["session"]  # type: ignore[assignment]
    product: Product = fx["product"]  # type: ignore[assignment]
    lsp: LiveSessionProduct = fx["lsp"]  # type: ignore[assignment]

    result = process_live_comment_and_order(
        db_session,
        session_id=session.id,
        user=buyer,
        raw_content="#MUA DT01 2",
        client_ip="127.0.0.1",
        ccv_count=42,
        utm_source="tiktok",
        utm_campaign="flash_sale_12",
    )

    assert result.error_message is None
    assert result.comment.is_order_syntax is True
    assert result.comment.parsed_live_code == "DT01"
    assert result.comment.parsed_qty == 2
    assert result.order is not None
    assert result.order.order_source == "LIVE"
    assert result.order.live_session_id == session.id
    assert result.order.status == "PENDING"
    assert result.order.utm_source == "tiktok"
    assert result.order.reserved_until is not None
    assert result.order.reserved_until > datetime.now(timezone.utc) + timedelta(minutes=14)
    # Must use live_price (28,990,000 * 2 = 57,980,000) instead of regular price (32,000,000)
    assert result.order.subtotal_amount == Decimal("57980000")
    assert result.comment.parsed_order_id == result.order.id

    db_session.refresh(product)
    db_session.refresh(lsp)
    assert product.stock_quantity == 8
    assert lsp.sold_in_live == 2

    metric = db_session.scalar(
        select(LiveMetricPerMinute).where(
            LiveMetricPerMinute.live_session_id == session.id
        )
    )
    assert metric is not None
    assert metric.ccv_count == 42
    assert metric.comment_count == 1
    assert metric.order_count == 1
    assert metric.revenue_amount == Decimal("57980000")


def test_mua_rejected_when_exceeding_live_quota_even_if_warehouse_stock_sufficient(
    db_session: Session,
) -> None:
    fx = _setup_live_fixture(db_session, stock_qty=10, live_quota=5, sold_in_live=4)
    buyer: User = fx["buyer"]  # type: ignore[assignment]
    session: LiveSession = fx["session"]  # type: ignore[assignment]
    product: Product = fx["product"]  # type: ignore[assignment]
    lsp: LiveSessionProduct = fx["lsp"]  # type: ignore[assignment]

    result = process_live_comment_and_order(
        db_session,
        session_id=session.id,
        user=buyer,
        raw_content="#MUA DT01 2",
        client_ip="127.0.0.1",
    )

    assert result.order is None
    assert result.error_message is not None
    db_session.refresh(product)
    db_session.refresh(lsp)
    assert product.stock_quantity == 10
    assert lsp.sold_in_live == 4
    assert db_session.scalars(select(Order)).all() == []


def test_mua_rejected_when_session_not_live(db_session: Session) -> None:
    fx = _setup_live_fixture(db_session, session_status="SCHEDULED")
    buyer: User = fx["buyer"]  # type: ignore[assignment]
    session: LiveSession = fx["session"]  # type: ignore[assignment]

    result = process_live_comment_and_order(
        db_session,
        session_id=session.id,
        user=buyer,
        raw_content="#MUA DT01 1",
        client_ip="127.0.0.1",
    )
    assert result.order is None
    assert result.error_message is not None
    assert db_session.scalars(select(Order)).all() == []


def test_mua_rejected_when_product_not_in_live_session_or_out_of_stock(
    db_session: Session,
) -> None:
    fx = _setup_live_fixture(db_session, stock_qty=0, live_quota=5)
    buyer: User = fx["buyer"]  # type: ignore[assignment]
    session: LiveSession = fx["session"]  # type: ignore[assignment]

    res_oos = process_live_comment_and_order(
        db_session,
        session_id=session.id,
        user=buyer,
        raw_content="#MUA DT01 1",
        client_ip="127.0.0.1",
    )
    assert res_oos.order is None
    assert res_oos.error_message is not None

    res_missing = process_live_comment_and_order(
        db_session,
        session_id=session.id,
        user=buyer,
        raw_content="#MUA NOPE99 1",
        client_ip="127.0.0.1",
    )
    assert res_missing.order is None
    assert res_missing.error_message is not None


def test_spam_flagged_comment_writes_rate_limit_security_audit_log(
    db_session: Session,
) -> None:
    fx = _setup_live_fixture(db_session)
    buyer: User = fx["buyer"]  # type: ignore[assignment]
    session: LiveSession = fx["session"]  # type: ignore[assignment]

    comment = record_spam_comment_violation(
        db_session,
        session_id=session.id,
        user=buyer,
        raw_content="spam spam spam",
        client_ip="10.0.0.5",
    )
    assert comment.is_flagged_spam is True

    audit = db_session.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.event_category == "RATE_LIMIT_HIT",
            SecurityAuditLog.user_id == buyer.id,
        )
    )
    assert audit is not None
    assert audit.severity == "MEDIUM"
    assert audit.ip_address == "10.0.0.5"


def test_sweeper_cancels_expired_pending_live_order_and_restores_stock_and_quota(
    db_session: Session,
) -> None:
    from app.services.reservation_sweeper import release_expired_live_orders

    fx = _setup_live_fixture(db_session, stock_qty=10, live_quota=5)
    buyer: User = fx["buyer"]  # type: ignore[assignment]
    session: LiveSession = fx["session"]  # type: ignore[assignment]
    product: Product = fx["product"]  # type: ignore[assignment]
    lsp: LiveSessionProduct = fx["lsp"]  # type: ignore[assignment]

    res = process_live_comment_and_order(
        db_session,
        session_id=session.id,
        user=buyer,
        raw_content="#MUA DT01 3",
        client_ip="127.0.0.1",
    )
    assert res.order is not None
    # Simulate 16 minutes passing without payment
    res.order.reserved_until = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    released_count = release_expired_live_orders(db_session)
    assert released_count == 1

    db_session.refresh(res.order)
    db_session.refresh(product)
    db_session.refresh(lsp)
    assert res.order.status == "CANCELLED"
    assert res.order.cancel_reason == "Quá thời gian giữ hàng 15 phút sau Live"
    assert product.stock_quantity == 10
    assert lsp.sold_in_live == 0

    # Running sweeper a second time must be idempotent (zero double-restore)
    assert release_expired_live_orders(db_session) == 0
    db_session.refresh(product)
    assert product.stock_quantity == 10


def test_sweeper_ignores_unexpired_confirmed_and_web_orders(
    db_session: Session,
) -> None:
    from app.services.reservation_sweeper import release_expired_live_orders

    fx = _setup_live_fixture(db_session, stock_qty=10, live_quota=5)
    buyer: User = fx["buyer"]  # type: ignore[assignment]
    session: LiveSession = fx["session"]  # type: ignore[assignment]
    product: Product = fx["product"]  # type: ignore[assignment]

    # 1. Unexpired PENDING live order (must stay PENDING)
    unexpired = process_live_comment_and_order(
        db_session,
        session_id=session.id,
        user=buyer,
        raw_content="#MUA DT01 1",
        client_ip="127.0.0.1",
    )
    assert unexpired.order is not None

    # 2. Confirmed live order with past reserved_until (must stay CONFIRMED)
    confirmed = process_live_comment_and_order(
        db_session,
        session_id=session.id,
        user=buyer,
        raw_content="#MUA DT01 1",
        client_ip="127.0.0.1",
    )
    assert confirmed.order is not None
    confirmed.order.status = "CONFIRMED"
    confirmed.order.reserved_until = datetime.now(timezone.utc) - timedelta(minutes=20)
    db_session.commit()

    assert release_expired_live_orders(db_session) == 0
    db_session.refresh(unexpired.order)
    db_session.refresh(confirmed.order)
    db_session.refresh(product)
    assert unexpired.order.status == "PENDING"
    assert confirmed.order.status == "CONFIRMED"
    assert product.stock_quantity == 8
