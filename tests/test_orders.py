"""TDD tests for shopping cart boundaries, coupon validation, and transactional checkout."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Brand, Coupon, Order, Product, User, WarrantyPolicy


def _setup_shop_data(db: Session) -> dict[str, int]:
    brand = Brand(name="Samsung", slug="samsung")
    warranty = WarrantyPolicy(
        name="12 Months", duration_months=12, coverage="Official warranty"
    )
    db.add_all([brand, warranty])
    db.flush()

    p1 = Product(
        sku="SKU-S25",
        live_code="DT02",
        name="Galaxy S25 Ultra",
        slug="galaxy-s25-ultra",
        price=Decimal("25000000"),
        stock_quantity=5,
        category="SMARTPHONE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
        specifications={"supports_5g": True},
    )
    p2 = Product(
        sku="SKU-CB01",
        live_code="CP01",
        name="Anker USB-C Cable 2m",
        slug="anker-usb-c-cable-2m",
        price=Decimal("250000"),
        stock_quantity=2,
        category="CABLE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
        specifications={"length_meters": 2.0},
    )
    p_hidden = Product(
        sku="SKU-HID",
        live_code="DT98",
        name="Hidden Phone",
        slug="hidden-phone",
        price=Decimal("1000000"),
        stock_quantity=10,
        category="SMARTPHONE",
        status="HIDDEN",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
    )
    db.add_all([p1, p2, p_hidden])

    now = datetime.now(timezone.utc)
    c_pct = Coupon(
        code="SALE10",
        discount_type="PERCENT",
        discount_value=Decimal("10"),
        min_order_amount=Decimal("1000000"),
        max_discount_amount=Decimal("1500000"),
        start_at=now - timedelta(days=1),
        end_at=now + timedelta(days=7),
        usage_limit=50,
        voucher_type="STANDARD",
    )
    c_expired = Coupon(
        code="EXPIRED50",
        discount_type="FIXED_AMOUNT",
        discount_value=Decimal("500000"),
        min_order_amount=Decimal("0"),
        start_at=now - timedelta(days=10),
        end_at=now - timedelta(days=1),
        usage_limit=50,
        voucher_type="STANDARD",
    )
    db.add_all([c_pct, c_expired])
    db.commit()
    return {"p1_id": p1.id, "p2_id": p2.id, "p_hidden_id": p_hidden.id}


def _create_and_login(client: TestClient, db: Session, email: str) -> User:
    user = User(
        full_name="Test Buyer",
        email=email,
        password_hash=hash_password("Password123!"),
        role="CUSTOMER",
        referral_code=f"REF-{email[:4].upper()}99",
    )
    db.add(user)
    db.commit()
    assert (
        client.post(
            "/api/auth/login", json={"email": email, "password": "Password123!"}
        ).status_code
        == 200
    )
    return user


def test_cart_add_update_remove_and_subtotal_calculation(
    client: TestClient, db_session: Session
) -> None:
    ids = _setup_shop_data(db_session)
    _create_and_login(client, db_session, "cart1@techlive.vn")

    added = client.post(
        "/api/cart/items", json={"product_id": ids["p2_id"], "quantity": 1}
    )
    assert added.status_code == 200
    assert int(added.json()["subtotal"]) == 250000
    item_id = added.json()["items"][0]["id"]

    updated = client.patch(f"/api/cart/items/{item_id}", json={"quantity": 2})
    assert updated.status_code == 200
    assert int(updated.json()["subtotal"]) == 500000

    removed = client.delete(f"/api/cart/items/{item_id}")
    assert removed.status_code == 200
    assert removed.json()["items"] == []
    assert int(removed.json()["subtotal"]) == 0


def test_cart_rejects_nonpositive_qty_exceeding_stock_or_inactive_product(
    client: TestClient, db_session: Session
) -> None:
    ids = _setup_shop_data(db_session)
    _create_and_login(client, db_session, "cart2@techlive.vn")

    assert (
        client.post(
            "/api/cart/items", json={"product_id": ids["p2_id"], "quantity": 0}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/cart/items", json={"product_id": ids["p2_id"], "quantity": 99}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/cart/items", json={"product_id": ids["p_hidden_id"], "quantity": 1}
        ).status_code
        == 400
    )


def test_validate_coupon_handles_percent_fixed_min_order_and_expiry(
    client: TestClient, db_session: Session
) -> None:
    _setup_shop_data(db_session)
    _create_and_login(client, db_session, "coupon@techlive.vn")

    # 10% of 25,000,000 capped at max_discount_amount 1,500,000
    ok = client.post(
        "/api/coupons/validate",
        json={"code": "sale10", "subtotal_amount": 25000000},
    )
    assert ok.status_code == 200
    assert ok.json()["valid"] is True
    assert int(ok.json()["discount_amount"]) == 1500000

    # Below min_order_amount
    too_low = client.post(
        "/api/coupons/validate",
        json={"code": "SALE10", "subtotal_amount": 500000},
    )
    assert too_low.status_code == 400

    # Expired coupon
    expired = client.post(
        "/api/coupons/validate",
        json={"code": "EXPIRED50", "subtotal_amount": 5000000},
    )
    assert expired.status_code == 400


def test_checkout_decrements_stock_snapshots_items_creates_payment_and_clears_cart(
    client: TestClient, db_session: Session
) -> None:
    ids = _setup_shop_data(db_session)
    _create_and_login(client, db_session, "checkout@techlive.vn")

    client.post("/api/cart/items", json={"product_id": ids["p1_id"], "quantity": 1})
    client.post("/api/cart/items", json={"product_id": ids["p2_id"], "quantity": 2})

    res = client.post(
        "/api/orders/checkout",
        json={
            "receiver_name": "Nguyen Minh",
            "receiver_phone": "0901122334",
            "shipping_address_text": "01 Vo Van Ngan, Thu Duc",
            "shipping_province": "TP. Ho Chi Minh",
            "coupon_code": "SALE10",
            "payment_method": "COD",
            "payment_gateway": "COD",
        },
    )
    assert res.status_code == 201
    order_data = res.json()
    assert order_data["order_code"].startswith("ORD-")
    assert order_data["status"] == "PENDING"
    assert order_data["order_source"] == "WEB"
    # 25,000,000 + 500,000 = 25,500,000; discount capped 1,500,000; free ship >= 5M -> 24,000,000
    assert int(order_data["subtotal_amount"]) == 25500000
    assert int(order_data["discount_amount"]) == 1500000
    assert int(order_data["shipping_fee"]) == 0
    assert int(order_data["total_amount"]) == 24000000
    assert len(order_data["items"]) == 2
    assert order_data["payment"]["gateway"] == "COD"

    # Cart cleared & stock decremented
    assert client.get("/api/cart").json()["items"] == []
    p1 = db_session.scalar(select(Product).where(Product.id == ids["p1_id"]))
    p2 = db_session.scalar(select(Product).where(Product.id == ids["p2_id"]))
    assert p1 is not None and p1.stock_quantity == 4
    assert p2 is not None and p2.stock_quantity == 0


def test_checkout_rolls_back_atomically_when_second_item_out_of_stock(
    client: TestClient, db_session: Session
) -> None:
    ids = _setup_shop_data(db_session)
    _create_and_login(client, db_session, "atomic@techlive.vn")

    client.post("/api/cart/items", json={"product_id": ids["p1_id"], "quantity": 1})
    client.post("/api/cart/items", json={"product_id": ids["p2_id"], "quantity": 2})

    # Simulate another buyer reducing p2 stock to 1 right before checkout
    p2 = db_session.scalar(select(Product).where(Product.id == ids["p2_id"]))
    assert p2 is not None
    p2.stock_quantity = 1
    db_session.commit()

    res = client.post(
        "/api/orders/checkout",
        json={
            "receiver_name": "Nguyen Minh",
            "receiver_phone": "0901122334",
            "shipping_address_text": "01 Vo Van Ngan, Thu Duc",
            "shipping_province": "TP. Ho Chi Minh",
        },
    )
    assert res.status_code == 409

    # p1 stock must remain untouched (5) and zero orders created
    db_session.expire_all()
    p1 = db_session.scalar(select(Product).where(Product.id == ids["p1_id"]))
    assert p1 is not None and p1.stock_quantity == 5
    assert db_session.scalars(select(Order)).all() == []


def test_cancel_pending_order_restores_stock_and_forbids_other_user(
    client: TestClient, db_session: Session
) -> None:
    ids = _setup_shop_data(db_session)
    _create_and_login(client, db_session, "owner@techlive.vn")

    client.post("/api/cart/items", json={"product_id": ids["p1_id"], "quantity": 2})
    created = client.post(
        "/api/orders/checkout",
        json={
            "receiver_name": "Owner",
            "receiver_phone": "0901122334",
            "shipping_address_text": "10 Le Loi",
            "shipping_province": "TP. Ho Chi Minh",
        },
    )
    order_code = created.json()["order_code"]

    # Another user cannot cancel someone else's order
    _create_and_login(client, db_session, "stranger@techlive.vn")
    assert (
        client.post(
            f"/api/orders/{order_code}/cancel", json={"reason": "Hijack"}
        ).status_code
        == 403
    )

    # Original owner cancels -> stock restored from 3 back to 5
    client.post(
        "/api/auth/login",
        json={"email": "owner@techlive.vn", "password": "Password123!"},
    )
    cancelled = client.post(
        f"/api/orders/{order_code}/cancel",
        json={"reason": "Changed shipping address"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert cancelled.json()["cancel_reason"] == "Changed shipping address"

    db_session.expire_all()
    p1 = db_session.scalar(select(Product).where(Product.id == ids["p1_id"]))
    assert p1 is not None and p1.stock_quantity == 5
