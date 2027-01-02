"""SSR storefront page tests and Jinja2 XSS auto-escape verification."""

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Brand, Product, ProductReview, User, WarrantyPolicy


def _seed_page_product(db: Session) -> tuple[Product, User]:
    brand = Brand(name="Apple", slug="apple")
    warranty = WarrantyPolicy(
        name="12 Months Official", duration_months=12, coverage="Hardware"
    )
    user = User(
        full_name="SSR Tester",
        email="ssr@techlive.vn",
        password_hash=hash_password("Password123!"),
        role="CUSTOMER",
        referral_code="REF-SSR001",
    )
    db.add_all([brand, warranty, user])
    db.flush()

    product = Product(
        sku="SKU-SSR01",
        live_code="DT10",
        name="iPhone 16 Pro 128GB",
        slug="iphone-16-pro-128gb",
        description="Official Vietnamese model",
        price=Decimal("26990000"),
        stock_quantity=12,
        category="SMARTPHONE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
        specifications={"chipset": "A18 Pro", "supports_5g": True},
    )
    db.add(product)
    db.flush()

    db.add(
        ProductReview(
            reviewer_id=user.id,
            product_id=product.id,
            rating=5,
            content="<script>alert('xss')</script>Great phone",
        )
    )
    db.commit()
    return product, user


def test_public_ssr_pages_return_200_and_escape_xss_reviews(
    client: TestClient, db_session: Session
) -> None:
    product, _ = _seed_page_product(db_session)

    home = client.get("/")
    assert home.status_code == 200
    assert "TechLive Store" in home.text
    assert "iPhone 16 Pro 128GB" in home.text

    catalog = client.get("/san-pham", params={"category": "SMARTPHONE"})
    assert catalog.status_code == 200
    assert "iPhone 16 Pro 128GB" in catalog.text

    detail = client.get(f"/san-pham/{product.slug}")
    assert detail.status_code == 200
    assert "DT10" in detail.text
    assert "<script>alert('xss')</script>" not in detail.text
    assert "&lt;script&gt;alert(&#39;xss&#39;)&lt;/script&gt;" in detail.text

    assert client.get("/dang-nhap").status_code == 200
    assert client.get("/dang-ky").status_code == 200


def test_authenticated_cart_and_checkout_ssr_pages(
    client: TestClient, db_session: Session
) -> None:
    product, _ = _seed_page_product(db_session)

    # Unauthenticated cart/checkout redirect to login
    assert client.get("/gio-hang", follow_redirects=False).status_code == 303
    assert client.get("/thanh-toan", follow_redirects=False).status_code == 303

    client.post(
        "/api/auth/login",
        json={"email": "ssr@techlive.vn", "password": "Password123!"},
    )
    client.post("/api/cart/items", json={"product_id": product.id, "quantity": 1})

    cart_page = client.get("/gio-hang")
    assert cart_page.status_code == 200
    assert "iPhone 16 Pro 128GB" in cart_page.text

    checkout_page = client.get("/thanh-toan")
    assert checkout_page.status_code == 200
    assert "26.990.000" in checkout_page.text
