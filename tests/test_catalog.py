"""TDD tests for product catalog search, JSONB spec filters, reviews, and Admin CRUD."""

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Brand, Product, ProductImage, User, WarrantyPolicy


def _seed_catalog_fixtures(db: Session) -> dict[str, int]:
    apple = Brand(name="Apple", slug="apple", description="Apple Inc.")
    anker = Brand(name="Anker", slug="anker", description="Anker Charging")
    warranty = WarrantyPolicy(
        name="12 Months Official",
        duration_months=12,
        coverage="Hardware defects",
        contact_info="1900-1234",
    )
    db.add_all([apple, anker, warranty])
    db.flush()

    iphone = Product(
        sku="SKU-IP16",
        live_code="DT01",
        name="iPhone 16 Pro Max 256GB",
        slug="iphone-16-pro-max-256gb",
        description="Flagship smartphone",
        price=Decimal("29990000"),
        stock_quantity=15,
        category="SMARTPHONE",
        status="ACTIVE",
        brand_id=apple.id,
        warranty_policy_id=warranty.id,
        specifications={"chipset": "A18 Pro", "storage_gb": 256, "supports_5g": True},
    )
    airpods = Product(
        sku="SKU-AP4",
        live_code="TN01",
        name="AirPods 4 ANC",
        slug="airpods-4-anc",
        description="Wireless earbuds with ANC",
        price=Decimal("4490000"),
        stock_quantity=25,
        category="EARPHONE",
        status="ACTIVE",
        brand_id=apple.id,
        warranty_policy_id=warranty.id,
        specifications={"has_anc": True, "is_wireless": True, "battery_life_hours": 30},
    )
    charger = Product(
        sku="SKU-ANK65",
        live_code="SC01",
        name="Anker Nano II 65W",
        slug="anker-nano-ii-65w",
        description="Compact GaN fast charger",
        price=Decimal("890000"),
        stock_quantity=40,
        category="CHARGER",
        status="ACTIVE",
        brand_id=anker.id,
        warranty_policy_id=warranty.id,
        specifications={"wattage_w": 65, "number_of_ports": 3, "is_fast_charge": True},
    )
    hidden = Product(
        sku="SKU-HID01",
        live_code="DT99",
        name="Hidden Draft Phone",
        slug="hidden-draft-phone",
        description="Not public",
        price=Decimal("10000000"),
        stock_quantity=5,
        category="SMARTPHONE",
        status="HIDDEN",
        brand_id=apple.id,
        warranty_policy_id=warranty.id,
        specifications={"supports_5g": True},
    )
    db.add_all([iphone, airpods, charger, hidden])
    db.flush()

    db.add(
        ProductImage(
            product_id=iphone.id,
            image_url="https://cdn.example.com/ip16.jpg",
            is_primary=True,
            sort_order=0,
        )
    )
    db.commit()
    return {
        "apple_id": apple.id,
        "anker_id": anker.id,
        "warranty_id": warranty.id,
        "iphone_id": iphone.id,
        "airpods_id": airpods.id,
        "charger_id": charger.id,
    }


def _login_user(client: TestClient, db: Session, email: str, role: str) -> User:
    user = User(
        full_name=f"User {role}",
        email=email,
        password_hash=hash_password("Password123!"),
        role=role,
        referral_code=f"REF-{role[:4]}01",
    )
    db.add(user)
    db.commit()
    res = client.post(
        "/api/auth/login", json={"email": email, "password": "Password123!"}
    )
    assert res.status_code == 200
    return user


def test_list_products_filters_by_category_brand_price_and_keyword(
    client: TestClient, db_session: Session
) -> None:
    ids = _seed_catalog_fixtures(db_session)

    res_cat = client.get("/api/products", params={"category": "CHARGER"})
    assert res_cat.status_code == 200
    assert res_cat.json()["total"] == 1
    assert res_cat.json()["items"][0]["live_code"] == "SC01"

    res_brand = client.get("/api/products", params={"brand_id": ids["apple_id"]})
    assert res_brand.status_code == 200
    assert res_brand.json()["total"] == 2

    res_price = client.get(
        "/api/products", params={"min_price": 1000000, "max_price": 5000000}
    )
    assert res_price.status_code == 200
    assert [p["live_code"] for p in res_price.json()["items"]] == ["TN01"]

    res_q = client.get("/api/products", params={"q": "iPhone"})
    assert res_q.status_code == 200
    assert [p["live_code"] for p in res_q.json()["items"]] == ["DT01"]


def test_list_products_filters_by_jsonb_specs(
    client: TestClient, db_session: Session
) -> None:
    _seed_catalog_fixtures(db_session)

    res_5g = client.get("/api/products", params={"supports_5g": "true"})
    assert res_5g.status_code == 200
    assert [p["live_code"] for p in res_5g.json()["items"]] == ["DT01"]

    res_anc = client.get("/api/products", params={"has_anc": "true"})
    assert res_anc.status_code == 200
    assert [p["live_code"] for p in res_anc.json()["items"]] == ["TN01"]

    res_fast = client.get("/api/products", params={"is_fast_charge": "true"})
    assert res_fast.status_code == 200
    assert [p["live_code"] for p in res_fast.json()["items"]] == ["SC01"]


def test_list_products_excludes_hidden_products_by_default(
    client: TestClient, db_session: Session
) -> None:
    _seed_catalog_fixtures(db_session)
    res = client.get("/api/products")
    assert res.status_code == 200
    codes = {p["live_code"] for p in res.json()["items"]}
    assert "DT99" not in codes
    assert res.json()["total"] == 3


def test_get_product_detail_returns_brand_warranty_images_and_average_rating(
    client: TestClient, db_session: Session
) -> None:
    ids = _seed_catalog_fixtures(db_session)
    _login_user(client, db_session, "rev@techlive.vn", "CUSTOMER")

    client.post(
        f"/api/products/{ids['iphone_id']}/reviews",
        json={"rating": 5, "content": "Excellent display and camera"},
    )
    client.post(
        f"/api/products/{ids['iphone_id']}/reviews",
        json={"rating": 4, "content": "Battery lasts all day"},
    )

    detail = client.get(f"/api/products/{ids['iphone_id']}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["brand"]["name"] == "Apple"
    assert body["warranty_policy"]["duration_months"] == 12
    assert len(body["images"]) == 1
    assert body["review_count"] == 2
    assert body["average_rating"] == 4.5


def test_create_and_update_product_requires_admin_or_staff_role(
    client: TestClient, db_session: Session
) -> None:
    ids = _seed_catalog_fixtures(db_session)
    _login_user(client, db_session, "customer@techlive.vn", "CUSTOMER")

    new_product = {
        "sku": "SKU-TB01",
        "live_code": "TB01",
        "name": "iPad Air M2",
        "slug": "ipad-air-m2",
        "description": "Thin tablet",
        "price": 16990000,
        "stock_quantity": 10,
        "category": "TABLET",
        "brand_id": ids["apple_id"],
        "warranty_policy_id": ids["warranty_id"],
        "specifications": {"chipset": "M2", "has_cellular": True},
    }
    assert client.post("/api/products", json=new_product).status_code == 403

    _login_user(client, db_session, "admin@techlive.vn", "ADMIN")
    created = client.post("/api/products", json=new_product)
    assert created.status_code == 201
    created_id = created.json()["id"]

    updated = client.put(
        f"/api/products/{created_id}",
        json={"price": 15990000, "stock_quantity": 8},
    )
    assert updated.status_code == 200
    assert int(updated.json()["price"]) == 15990000
    assert updated.json()["stock_quantity"] == 8


def test_authenticated_customer_can_post_valid_review_and_invalid_rating_rejected(
    client: TestClient, db_session: Session
) -> None:
    ids = _seed_catalog_fixtures(db_session)

    # Unauthenticated must be rejected
    unauth = client.post(
        f"/api/products/{ids['iphone_id']}/reviews",
        json={"rating": 5, "content": "No login"},
    )
    assert unauth.status_code == 401

    _login_user(client, db_session, "buyer@techlive.vn", "CUSTOMER")
    bad_rating = client.post(
        f"/api/products/{ids['iphone_id']}/reviews",
        json={"rating": 6, "content": "Out of bounds"},
    )
    assert bad_rating.status_code == 422

    ok = client.post(
        f"/api/products/{ids['iphone_id']}/reviews",
        json={"rating": 5, "content": "Great device"},
    )
    assert ok.status_code == 201
    assert ok.json()["rating"] == 5
