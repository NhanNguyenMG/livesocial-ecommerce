"""Pydantic v2 schemas for VNPay Sandbox, VietQR HMAC payments, and results."""

from pydantic import BaseModel


class PaymentCreateRequest(BaseModel):
    """Request payload for initiating payment on a pending order."""

    order_code: str


class VnpayCreateUrlOut(BaseModel):
    """VNPay Sandbox redirect URL and test callback URLs."""

    payment_url: str
    sandbox_return_url: str
    tampered_return_url: str
    order_code: str
    amount: int


class VietqrCreateOut(BaseModel):
    """Dynamic VietQR payment details and sandbox HMAC signature."""

    qr_url: str
    order_code: str
    amount: int
    transaction_ref: str
    sandbox_signature: str
    bank_id: str
    account_no: str
    account_name: str


class VietqrConfirmRequest(BaseModel):
    """Callback payload for verifying and confirming a VietQR transfer."""

    order_code: str
    transaction_ref: str
    amount: int
    signature: str


class PaymentResultOut(BaseModel):
    """Normalized payment verification outcome returned to clients."""

    order_code: str
    order_status: str
    payment_status: str
    checksum_valid: bool
    transaction_ref: str | None = None
    invoice_hash: str | None = None
