"""Tests for VNPay Sandbox, VietQR HMAC verification, PDF+QR invoices, and certificate check."""

from decimal import Decimal
import urllib.parse

from fastapi.templating import Jinja2Templates
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.core.config import settings
from app.core.security import hash_password
from app.main import app
from app.models import (
    Brand,
    Order,
    Payment,
    Product,
    SecurityAuditLog,
    User,
    WarrantyPolicy,
)
from app.routers import payments
from app.services import invoice_pdf_service, payment_service


@pytest.fixture(autouse=True)
def _mount_payments_router() -> None:
    """Ensure payments router is attached even before app/main.py wires it."""
    if not any(
        getattr(route, "path", None) == "/api/payments/vietqr/create"
        for route in app.routes
    ):
        app.include_router(payments.router)


def _create_user_and_login(
    client: TestClient,
    db: Session,
    email: str,
    *,
    role: str = "CUSTOMER",
) -> User:
    user = User(
        full_name="Nguyen Van An",
        email=email,
        password_hash=hash_password("Password123!"),
        role=role,
        referral_code=f"REF-{email.split('@')[0].upper()[:8]}",
    )
    db.add(user)
    db.commit()
    login_res = client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_res.status_code == 200
    return user


def _create_pending_order(
    client: TestClient,
    db: Session,
    email: str = "buyer@techlive.vn",
) -> tuple[User, str, int]:
    user = _create_user_and_login(client, db, email)
    brand = Brand(name="Apple", slug=f"apple-{user.id}")
    warranty = WarrantyPolicy(
        name="12 Months Official",
        duration_months=12,
        coverage="Official service center warranty",
    )
    db.add_all([brand, warranty])
    db.flush()

    product = Product(
        sku=f"SKU-IP16-{user.id}",
        live_code=f"DT{user.id:02d}",
        name="iPhone 16 Pro Max 256GB",
        slug=f"iphone-16-pro-max-{user.id}",
        price=Decimal("25000000"),
        stock_quantity=10,
        category="SMARTPHONE",
        status="ACTIVE",
        brand_id=brand.id,
        warranty_policy_id=warranty.id,
    )
    db.add(product)
    db.commit()

    add_res = client.post(
        "/api/cart/items",
        json={"product_id": product.id, "quantity": 1},
    )
    assert add_res.status_code == 200

    checkout_res = client.post(
        "/api/orders/checkout",
        json={
            "receiver_name": "Nguyen Van An",
            "receiver_phone": "0901234567",
            "shipping_address_text": "01 Vo Van Ngan, Thu Duc",
            "shipping_province": "TP. Ho Chi Minh",
            "payment_method": "E_WALLET",
            "payment_gateway": "VNPAY",
        },
    )
    assert checkout_res.status_code == 201
    order_data = checkout_res.json()
    return user, order_data["order_code"], int(Decimal(order_data["total_amount"]))


def test_vnpay_create_url_and_valid_return_confirms_order_and_hashes_invoice(
    client: TestClient, db_session: Session
) -> None:
    _, order_code, amount = _create_pending_order(client, db_session, "vnpay_ok@techlive.vn")

    create_res = client.post(
        "/api/payments/vnpay/create-url",
        json={"order_code": order_code},
    )
    assert create_res.status_code == 200
    payload = create_res.json()
    assert payload["order_code"] == order_code
    assert payload["amount"] == amount
    assert f"vnp_TxnRef={order_code}" in payload["payment_url"]
    assert f"vnp_Amount={amount * 100}" in payload["payment_url"]
    assert "vnp_SecureHash=" in payload["payment_url"]
    assert payload["sandbox_return_url"].startswith("/api/payments/vnpay/return?")
    assert payload["tampered_return_url"] != payload["sandbox_return_url"]

    return_res = client.get(f"{payload['sandbox_return_url']}&format=json")
    assert return_res.status_code == 200
    result = return_res.json()
    assert result["order_code"] == order_code
    assert result["order_status"] == "CONFIRMED"
    assert result["payment_status"] == "SUCCESS"
    assert result["checksum_valid"] is True
    assert result["transaction_ref"].startswith("VNP")
    assert result["invoice_hash"] is not None
    assert len(result["invoice_hash"]) == 64

    db_session.expire_all()
    order = db_session.scalar(select(Order).where(Order.order_code == order_code))
    assert order is not None
    assert order.status == "CONFIRMED"
    assert order.invoice_hash == result["invoice_hash"]
    assert order.payment is not None
    assert order.payment.status == "SUCCESS"
    assert order.payment.checksum_valid is True
    assert order.payment.paid_at is not None

    redirect_res = client.get(payload["sandbox_return_url"], follow_redirects=False)
    assert redirect_res.status_code == 303
    assert redirect_res.headers["location"] == f"/don-hang/{order_code}?payment=success"

    accept_json_res = client.get(
        payload["sandbox_return_url"],
        headers={"Accept": "application/json"},
        follow_redirects=False,
    )
    assert accept_json_res.status_code == 200
    assert accept_json_res.json()["order_status"] == "CONFIRMED"


def test_vnpay_tampered_checksum_returns_400_and_logs_critical_audit(
    client: TestClient, db_session: Session
) -> None:
    user, order_code, _ = _create_pending_order(client, db_session, "vnpay_bad@techlive.vn")

    create_res = client.post(
        "/api/payments/vnpay/create-url",
        json={"order_code": order_code},
    )
    assert create_res.status_code == 200
    tampered_url = create_res.json()["tampered_return_url"]

    bad_res = client.get(f"{tampered_url}&format=json")
    assert bad_res.status_code == 400
    assert "checksum" in bad_res.json()["detail"].lower()

    db_session.expire_all()
    order = db_session.scalar(select(Order).where(Order.order_code == order_code))
    assert order is not None
    assert order.status == "PENDING"
    assert order.invoice_hash is None
    assert order.payment is not None
    assert order.payment.status == "FAILED"
    assert order.payment.checksum_valid is False
    assert order.payment.error_code == "INVALID_CHECKSUM"

    audit = db_session.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.event_category == "PAYMENT_CHECKSUM_FAIL"
        )
    )
    assert audit is not None
    assert audit.severity == "CRITICAL"
    assert audit.user_id == user.id
    assert audit.details["gateway"] == "VNPAY"
    assert audit.details["order_code"] == order_code


def test_vnpay_valid_signature_nonzero_code_marks_payment_failed(
    client: TestClient, db_session: Session
) -> None:
    _, order_code, amount = _create_pending_order(client, db_session, "vnpay_cancel@techlive.vn")

    params = {
        "vnp_TmnCode": settings.vnpay_tmn_code,
        "vnp_Amount": str(amount * 100),
        "vnp_TxnRef": order_code,
        "vnp_ResponseCode": "24",
        "vnp_TransactionNo": "VNPFAILED001",
    }
    params["vnp_SecureHash"] = payment_service.sign_vnpay_params(
        params, settings.vnpay_hash_secret
    )
    query = urllib.parse.urlencode(params)

    res = client.get(f"/api/payments/vnpay/return?{query}&format=json")
    assert res.status_code == 200
    data = res.json()
    assert data["order_status"] == "PENDING"
    assert data["payment_status"] == "FAILED"
    assert data["checksum_valid"] is True

    db_session.expire_all()
    payment = db_session.scalar(
        select(Payment).join(Order).where(Order.order_code == order_code)
    )
    assert payment is not None
    assert payment.error_code == "24"
    assert db_session.scalars(select(SecurityAuditLog)).all() == []


def test_vietqr_create_and_valid_confirm_confirms_order(
    client: TestClient, db_session: Session
) -> None:
    _, order_code, amount = _create_pending_order(client, db_session, "vietqr_ok@techlive.vn")

    first = client.post("/api/payments/vietqr/create", json={"order_code": order_code})
    assert first.status_code == 200
    qr_data = first.json()
    assert "img.vietqr.io/image/" in qr_data["qr_url"]
    assert f"amount={amount}" in qr_data["qr_url"]
    assert f"addInfo={order_code}" in qr_data["qr_url"]
    assert qr_data["transaction_ref"].startswith(f"VQR-{order_code}-")
    assert qr_data["bank_id"] == settings.vietqr_bank_id

    # Second create call reuses existing pending VietQR transaction_ref
    second = client.post("/api/payments/vietqr/create", json={"order_code": order_code})
    assert second.status_code == 200
    assert second.json()["transaction_ref"] == qr_data["transaction_ref"]

    confirm_res = client.post(
        "/api/payments/vietqr/confirm-sandbox",
        json={
            "order_code": order_code,
            "transaction_ref": qr_data["transaction_ref"],
            "amount": amount,
            "signature": qr_data["sandbox_signature"],
        },
    )
    assert confirm_res.status_code == 200
    result = confirm_res.json()
    assert result["order_status"] == "CONFIRMED"
    assert result["payment_status"] == "SUCCESS"
    assert result["checksum_valid"] is True
    assert result["transaction_ref"] == qr_data["transaction_ref"]
    assert len(result["invoice_hash"]) == 64


def test_vietqr_tampered_signature_and_amount_return_400_and_log_critical(
    client: TestClient, db_session: Session
) -> None:
    user, order_code, amount = _create_pending_order(client, db_session, "vietqr_bad@techlive.vn")

    qr_data = client.post(
        "/api/payments/vietqr/create", json={"order_code": order_code}
    ).json()

    tampered_sig_res = client.post(
        "/api/payments/vietqr/confirm-sandbox",
        json={
            "order_code": order_code,
            "transaction_ref": qr_data["transaction_ref"],
            "amount": amount,
            "signature": "deadbeef" * 8,
        },
    )
    assert tampered_sig_res.status_code == 400

    # Even if signature matches a tampered amount, order amount mismatch must reject
    forged_amount = 1000
    forged_sig = payment_service.sign_vietqr_callback(
        order_code, forged_amount, qr_data["transaction_ref"], settings.secret_key
    )
    tampered_amt_res = client.post(
        "/api/payments/vietqr/confirm-sandbox",
        json={
            "order_code": order_code,
            "transaction_ref": qr_data["transaction_ref"],
            "amount": forged_amount,
            "signature": forged_sig,
        },
    )
    assert tampered_amt_res.status_code == 400

    db_session.expire_all()
    order = db_session.scalar(select(Order).where(Order.order_code == order_code))
    assert order is not None
    assert order.status == "PENDING"
    assert order.payment is not None
    assert order.payment.status == "FAILED"
    assert order.payment.checksum_valid is False
    assert order.payment.error_code == "INVALID_CHECKSUM"

    audits = list(
        db_session.scalars(
            select(SecurityAuditLog).where(
                SecurityAuditLog.event_category == "PAYMENT_CHECKSUM_FAIL"
            )
        ).all()
    )
    assert len(audits) == 2
    assert all(a.severity == "CRITICAL" and a.user_id == user.id for a in audits)
    assert all(a.details["gateway"] == "VIETQR" for a in audits)


def test_invoice_pdf_endpoint_and_authorization_guards(
    client: TestClient, db_session: Session
) -> None:
    _, order_code, amount = _create_pending_order(client, db_session, "pdf_owner@techlive.vn")

    # Pending order cannot generate PDF invoice
    pending_pdf = client.get(f"/api/orders/{order_code}/invoice.pdf")
    assert pending_pdf.status_code == 400

    # Confirm order via VietQR
    qr_data = client.post(
        "/api/payments/vietqr/create", json={"order_code": order_code}
    ).json()
    confirm_res = client.post(
        "/api/payments/vietqr/confirm-sandbox",
        json={
            "order_code": order_code,
            "transaction_ref": qr_data["transaction_ref"],
            "amount": amount,
            "signature": qr_data["sandbox_signature"],
        },
    )
    assert confirm_res.status_code == 200

    pdf_res = client.get(f"/api/orders/{order_code}/invoice.pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert f'invoice-{order_code}.pdf' in pdf_res.headers["content-disposition"]
    assert pdf_res.content.startswith(b"%PDF-")
    assert b"%%EOF" in pdf_res.content[-64:]
    assert len(pdf_res.content) > 1000

    # Staff/Admin can also download customer invoice PDF
    _create_user_and_login(client, db_session, "staff_pdf@techlive.vn", role="STAFF")
    staff_pdf_res = client.get(f"/api/orders/{order_code}/invoice.pdf")
    assert staff_pdf_res.status_code == 200
    assert staff_pdf_res.content.startswith(b"%PDF-")

    # Another customer cannot download someone else's invoice
    _create_user_and_login(client, db_session, "stranger_pdf@techlive.vn")
    forbidden_res = client.get(f"/api/orders/{order_code}/invoice.pdf")
    assert forbidden_res.status_code == 403


def test_invoice_pdf_generates_hash_for_confirmed_order_with_vietnamese_text(
    client: TestClient, db_session: Session
) -> None:
    _, order_code, _ = _create_pending_order(client, db_session, "cod_confirmed@techlive.vn")
    order = db_session.scalar(select(Order).where(Order.order_code == order_code))
    assert order is not None
    order.receiver_name = "Nguyễn Thị Minh Thư"
    order.shipping_address_text = "01 Võ Văn Ngân, Phường Linh Chiểu, TP. Thủ Đức"
    order.status = "CONFIRMED"
    order.invoice_hash = None
    db_session.commit()

    pdf_bytes = invoice_pdf_service.generate_invoice_pdf_bytes(
        db_session, order, settings.base_url
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1000

    db_session.expire_all()
    refreshed = db_session.scalar(select(Order).where(Order.order_code == order_code))
    assert refreshed is not None
    assert refreshed.invoice_hash is not None
    assert len(refreshed.invoice_hash) == 64


def test_verify_invoice_certificate_and_template_rendering(
    client: TestClient, db_session: Session
) -> None:
    _, order_code, amount = _create_pending_order(client, db_session, "verify@techlive.vn")

    qr_data = client.post(
        "/api/payments/vietqr/create", json={"order_code": order_code}
    ).json()
    confirm_res = client.post(
        "/api/payments/vietqr/confirm-sandbox",
        json={
            "order_code": order_code,
            "transaction_ref": qr_data["transaction_ref"],
            "amount": amount,
            "signature": qr_data["sandbox_signature"],
        },
    )
    invoice_hash = confirm_res.json()["invoice_hash"]

    valid_cert = invoice_pdf_service.verify_invoice_certificate(
        db_session, order_code, invoice_hash
    )
    assert valid_cert["found"] is True
    assert valid_cert["valid"] is True
    assert valid_cert["order"] is not None
    assert valid_cert["expected_hash_prefix"] == invoice_hash[:12]

    wrong_cert = invoice_pdf_service.verify_invoice_certificate(
        db_session, order_code, "f" * 64
    )
    assert wrong_cert["found"] is True
    assert wrong_cert["valid"] is False

    missing_cert = invoice_pdf_service.verify_invoice_certificate(
        db_session, "ORD-DOES-NOT-EXIST", invoice_hash
    )
    assert missing_cert["found"] is False
    assert missing_cert["valid"] is False
    assert missing_cert["order"] is None

    templates = Jinja2Templates(directory="app/templates")
    mock_request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": f"/xac-thuc-hoa-don/{order_code}",
            "headers": [],
        }
    )
    valid_html = templates.TemplateResponse(
        request=mock_request,
        name="shop/verify_invoice.html",
        context={"order_code": order_code, **valid_cert},
    ).body.decode("utf-8")
    assert "HÓA ĐƠN HỢP LỆ" in valid_html
    assert order_code in valid_html
    assert 'href="/"' in valid_html

    invalid_html = templates.TemplateResponse(
        request=mock_request,
        name="shop/verify_invoice.html",
        context={"order_code": order_code, **wrong_cert},
    ).body.decode("utf-8")
    assert "CHỨNG TỪ KHÔNG HỢP LỆ" in invalid_html


def test_payment_endpoint_auth_ownership_and_status_guards(
    client: TestClient, db_session: Session
) -> None:
    _, order_code, amount = _create_pending_order(client, db_session, "guard_owner@techlive.vn")

    # Different user cannot initiate VNPay or VietQR payment on another user's order
    _create_user_and_login(client, db_session, "guard_other@techlive.vn")
    assert (
        client.post(
            "/api/payments/vnpay/create-url", json={"order_code": order_code}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/payments/vietqr/create", json={"order_code": order_code}
        ).status_code
        == 403
    )

    # Non-existent order returns 404
    assert (
        client.post(
            "/api/payments/vnpay/create-url", json={"order_code": "ORD-MISSING"}
        ).status_code
        == 404
    )

    # Confirm via owner, then creating another payment URL returns 400
    client.post(
        "/api/auth/login",
        json={"email": "guard_owner@techlive.vn", "password": "Password123!"},
    )
    qr_data = client.post(
        "/api/payments/vietqr/create", json={"order_code": order_code}
    ).json()
    client.post(
        "/api/payments/vietqr/confirm-sandbox",
        json={
            "order_code": order_code,
            "transaction_ref": qr_data["transaction_ref"],
            "amount": amount,
            "signature": qr_data["sandbox_signature"],
        },
    )
    assert (
        client.post(
            "/api/payments/vnpay/create-url", json={"order_code": order_code}
        ).status_code
        == 400
    )

    # Unauthenticated access is rejected with 401
    client.post("/api/auth/logout")
    assert (
        client.post(
            "/api/payments/vnpay/create-url", json={"order_code": order_code}
        ).status_code
        == 401
    )
