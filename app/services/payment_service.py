"""VNPay Sandbox, VietQR HMAC verification, and invoice SHA-256 hashing service."""

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import hmac
import logging
import secrets
from typing import Any
import urllib.parse

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Order, Payment, SecurityAuditLog, User
from app.repositories import order_repo
from app.schemas.payment import (
    PaymentResultOut,
    VietqrConfirmRequest,
    VietqrCreateOut,
    VnpayCreateUrlOut,
)

logger = logging.getLogger(__name__)


def sign_vnpay_params(params: dict[str, str], secret: str) -> str:
    """Compute VNPay HMAC-SHA512 hex digest over sorted non-signature parameters."""
    filtered = sorted(
        (k, str(v))
        for k, v in params.items()
        if k not in {"vnp_SecureHash", "vnp_SecureHashType"} and v is not None
    )
    query_string = "&".join(
        f"{k}={urllib.parse.quote_plus(v)}" for k, v in filtered
    )
    return hmac.new(
        secret.encode("utf-8"),
        query_string.encode("utf-8"),
        hashlib.sha512,
    ).hexdigest()


def verify_vnpay_signature(params: dict[str, str], secret: str) -> bool:
    """Validate VNPay HMAC-SHA512 checksum using constant-time comparison."""
    provided_hash = (params.get("vnp_SecureHash") or "").strip().lower()
    if not provided_hash:
        return False
    expected_hash = sign_vnpay_params(params, secret).lower()
    return hmac.compare_digest(provided_hash, expected_hash)


def compute_invoice_hash(
    order_code: str,
    total_amount: Decimal | int,
    paid_at: datetime,
    secret_key: str,
) -> str:
    """Compute SHA-256 invoice integrity digest bound to order, amount, timestamp, and key."""
    raw = f"{order_code}|{int(total_amount)}|{paid_at.isoformat()}|{secret_key}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def sign_vietqr_callback(
    order_code: str,
    amount: int,
    transaction_ref: str,
    secret: str,
) -> str:
    """Compute HMAC-SHA256 signature for VietQR sandbox confirmation callbacks."""
    payload = f"{order_code}|{amount}|{transaction_ref}"
    return hmac.new(
        secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _get_owned_pending_order(db: Session, user: User, order_code: str) -> Order:
    order = order_repo.get_order_by_code(db, order_code.strip())
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )
    if order.user_id != user.id and user.role not in ("ADMIN", "STAFF"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to pay for this order",
        )
    if order.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PENDING orders can be paid",
        )
    return order


def _ensure_payment_row(
    db: Session,
    order: Order,
    *,
    gateway: str,
    method: str,
) -> Payment:
    payment = order.payment
    if payment is None:
        payment = Payment(
            order_id=order.id,
            method=method,
            gateway=gateway,
            amount=order.total_amount,
            status="PENDING",
            checksum_valid=True,
        )
        db.add(payment)
        db.flush()
    else:
        payment.gateway = gateway
        payment.method = method
        payment.amount = order.total_amount
    return payment


def _record_checksum_failure(
    db: Session,
    order: Order,
    payment: Payment,
    *,
    gateway: str,
    client_ip: str,
    extra_details: dict[str, Any] | None = None,
) -> None:
    payment.status = "FAILED"
    payment.checksum_valid = False
    payment.error_code = "INVALID_CHECKSUM"
    details: dict[str, Any] = {
        "gateway": gateway,
        "order_code": order.order_code,
    }
    if extra_details:
        details.update(extra_details)
    db.add(
        SecurityAuditLog(
            user_id=order.user_id,
            ip_address=client_ip,
            event_category="PAYMENT_CHECKSUM_FAIL",
            severity="CRITICAL",
            details=details,
        )
    )
    db.commit()
    logger.warning(
        "Checksum verification failed for gateway=%s order=%s ip=%s",
        gateway,
        order.order_code,
        client_ip,
    )


def _mark_payment_confirmed(
    db: Session,
    order: Order,
    payment: Payment,
    *,
    transaction_ref: str,
) -> PaymentResultOut:
    paid_at = datetime.now(timezone.utc)
    payment.status = "SUCCESS"
    payment.checksum_valid = True
    payment.error_code = None
    payment.transaction_ref = transaction_ref
    payment.paid_at = paid_at
    order.status = "CONFIRMED"
    order.invoice_hash = compute_invoice_hash(
        order.order_code,
        order.total_amount,
        paid_at,
        settings.secret_key,
    )
    db.commit()
    return PaymentResultOut(
        order_code=order.order_code,
        order_status=order.status,
        payment_status=payment.status,
        checksum_valid=True,
        transaction_ref=payment.transaction_ref,
        invoice_hash=order.invoice_hash,
    )


def create_vnpay_payment_url(
    db: Session,
    user: User,
    order_code: str,
    client_ip: str,
) -> VnpayCreateUrlOut:
    """Create a signed VNPay Sandbox payment URL plus valid/tampered test return URLs."""
    order = _get_owned_pending_order(db, user, order_code)
    payment = _ensure_payment_row(db, order, gateway="VNPAY", method="E_WALLET")
    payment.status = "PENDING"
    payment.checksum_valid = True
    payment.error_code = None

    now = datetime.now(timezone.utc)
    vnp_amount = str(int(order.total_amount) * 100)
    vnp_params: dict[str, str] = {
        "vnp_Version": "2.1.0",
        "vnp_Command": "pay",
        "vnp_TmnCode": settings.vnpay_tmn_code,
        "vnp_Amount": vnp_amount,
        "vnp_CurrCode": "VND",
        "vnp_TxnRef": order.order_code,
        "vnp_OrderInfo": f"Thanh toan {order.order_code}",
        "vnp_OrderType": "other",
        "vnp_Locale": "vn",
        "vnp_ReturnUrl": settings.vnpay_return_url,
        "vnp_IpAddr": client_ip,
        "vnp_CreateDate": now.strftime("%Y%m%d%H%M%S"),
    }
    secure_hash = sign_vnpay_params(vnp_params, settings.vnpay_hash_secret)
    payment_query = urllib.parse.urlencode(
        sorted(vnp_params.items()) + [("vnp_SecureHash", secure_hash)]
    )
    payment_url = f"{settings.vnpay_payment_url}?{payment_query}"

    tx_no = f"VNP{now.strftime('%Y%m%d%H%M%S')}{secrets.token_hex(2).upper()}"
    return_params: dict[str, str] = {
        "vnp_TmnCode": settings.vnpay_tmn_code,
        "vnp_Amount": vnp_amount,
        "vnp_TxnRef": order.order_code,
        "vnp_OrderInfo": f"Thanh toan {order.order_code}",
        "vnp_ResponseCode": "00",
        "vnp_TransactionNo": tx_no,
        "vnp_PayDate": now.strftime("%Y%m%d%H%M%S"),
    }
    return_hash = sign_vnpay_params(return_params, settings.vnpay_hash_secret)
    sandbox_query = urllib.parse.urlencode(
        sorted(return_params.items()) + [("vnp_SecureHash", return_hash)]
    )
    sandbox_return_url = f"/api/payments/vnpay/return?{sandbox_query}"

    tampered_prefix = "0" if return_hash[0] != "0" else "1"
    tampered_hash = tampered_prefix + return_hash[1:]
    tampered_query = urllib.parse.urlencode(
        sorted(return_params.items()) + [("vnp_SecureHash", tampered_hash)]
    )
    tampered_return_url = f"/api/payments/vnpay/return?{tampered_query}"

    db.commit()
    return VnpayCreateUrlOut(
        payment_url=payment_url,
        sandbox_return_url=sandbox_return_url,
        tampered_return_url=tampered_return_url,
        order_code=order.order_code,
        amount=int(order.total_amount),
    )


def handle_vnpay_return(
    db: Session,
    params: dict[str, str],
    client_ip: str,
) -> PaymentResultOut:
    """Verify VNPay return parameters and transition order/payment state accordingly."""
    order_code = (params.get("vnp_TxnRef") or "").strip()
    order = order_repo.get_order_by_code(db, order_code) if order_code else None
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    payment = _ensure_payment_row(db, order, gateway="VNPAY", method="E_WALLET")

    if not verify_vnpay_signature(params, settings.vnpay_hash_secret):
        _record_checksum_failure(
            db, order, payment, gateway="VNPAY", client_ip=client_ip
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid VNPay checksum",
        )

    response_code = params.get("vnp_ResponseCode")
    if response_code == "00":
        if order.status == "CANCELLED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot confirm a cancelled order",
            )
        if (
            order.status in ("CONFIRMED", "PROCESSING", "SHIPPING", "DELIVERED")
            and payment.status == "SUCCESS"
            and order.invoice_hash
        ):
            return PaymentResultOut(
                order_code=order.order_code,
                order_status=order.status,
                payment_status=payment.status,
                checksum_valid=True,
                transaction_ref=payment.transaction_ref,
                invoice_hash=order.invoice_hash,
            )

        tx_ref = params.get("vnp_TransactionNo") or f"VNP-{order.order_code}"
        return _mark_payment_confirmed(db, order, payment, transaction_ref=tx_ref)

    payment.status = "FAILED"
    payment.checksum_valid = True
    payment.error_code = response_code or "FAILED"
    db.commit()
    return PaymentResultOut(
        order_code=order.order_code,
        order_status=order.status,
        payment_status=payment.status,
        checksum_valid=True,
        transaction_ref=payment.transaction_ref,
        invoice_hash=order.invoice_hash,
    )


def create_vietqr_payment(
    db: Session,
    user: User,
    order_code: str,
) -> VietqrCreateOut:
    """Create or reuse a dynamic VietQR payment intent with a signed sandbox callback."""
    order = _get_owned_pending_order(db, user, order_code)
    payment = _ensure_payment_row(
        db, order, gateway="VIETQR", method="BANK_TRANSFER"
    )

    if payment.transaction_ref and payment.transaction_ref.startswith("VQR-"):
        transaction_ref = payment.transaction_ref
    else:
        transaction_ref = f"VQR-{order.order_code}-{secrets.token_hex(2).upper()}"
        payment.transaction_ref = transaction_ref

    payment.status = "PENDING"
    payment.checksum_valid = True
    payment.error_code = None

    amount_int = int(order.total_amount)
    encoded_account_name = urllib.parse.quote(settings.vietqr_account_name)
    qr_url = (
        f"https://img.vietqr.io/image/{settings.vietqr_bank_id}-"
        f"{settings.vietqr_account_no}-compact.png"
        f"?amount={amount_int}&addInfo={order.order_code}"
        f"&accountName={encoded_account_name}"
    )
    sandbox_signature = sign_vietqr_callback(
        order.order_code,
        amount_int,
        transaction_ref,
        settings.secret_key,
    )

    db.commit()
    return VietqrCreateOut(
        qr_url=qr_url,
        order_code=order.order_code,
        amount=amount_int,
        transaction_ref=transaction_ref,
        sandbox_signature=sandbox_signature,
        bank_id=settings.vietqr_bank_id,
        account_no=settings.vietqr_account_no,
        account_name=settings.vietqr_account_name,
    )


def confirm_vietqr_sandbox(
    db: Session,
    payload: VietqrConfirmRequest,
    client_ip: str,
) -> PaymentResultOut:
    """Verify VietQR HMAC-SHA256 callback signature and amount before confirming order."""
    order = order_repo.get_order_by_code(db, payload.order_code.strip())
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    payment = _ensure_payment_row(
        db, order, gateway="VIETQR", method="BANK_TRANSFER"
    )

    expected_sig = sign_vietqr_callback(
        payload.order_code,
        payload.amount,
        payload.transaction_ref,
        settings.secret_key,
    ).lower()
    provided_sig = (payload.signature or "").strip().lower()
    amount_valid = payload.amount == int(order.total_amount)
    sig_valid = bool(provided_sig) and hmac.compare_digest(provided_sig, expected_sig)

    if not (amount_valid and sig_valid):
        _record_checksum_failure(
            db,
            order,
            payment,
            gateway="VIETQR",
            client_ip=client_ip,
            extra_details={"provided_amount": payload.amount},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid VietQR HMAC signature",
        )

    if order.status == "CANCELLED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot confirm a cancelled order",
        )

    if (
        order.status in ("CONFIRMED", "PROCESSING", "SHIPPING", "DELIVERED")
        and payment.status == "SUCCESS"
        and order.invoice_hash
    ):
        return PaymentResultOut(
            order_code=order.order_code,
            order_status=order.status,
            payment_status=payment.status,
            checksum_valid=True,
            transaction_ref=payment.transaction_ref,
            invoice_hash=order.invoice_hash,
        )

    return _mark_payment_confirmed(
        db,
        order,
        payment,
        transaction_ref=payload.transaction_ref,
    )
