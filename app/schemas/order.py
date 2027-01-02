"""Pydantic v2 schemas for cart, coupon validation, checkout, and orders."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PaymentMethod = Literal["COD", "BANK_TRANSFER", "E_WALLET"]
PaymentGateway = Literal["COD", "VNPAY", "VIETQR"]


class CartItemAdd(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=99)


class CartItemUpdate(BaseModel):
    quantity: int = Field(ge=1, le=99)


class CartItemOut(BaseModel):
    id: int
    product_id: int
    product_name: str
    product_slug: str
    live_code: str
    unit_price: Decimal
    quantity: int
    line_total: Decimal
    stock_quantity: int
    image_url: str | None = None


class CartOut(BaseModel):
    items: list[CartItemOut]
    total_quantity: int
    subtotal: Decimal


class CouponValidateRequest(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    subtotal_amount: Decimal = Field(ge=0)


class CouponValidateOut(BaseModel):
    valid: bool
    code: str
    voucher_type: str
    discount_amount: Decimal
    final_subtotal: Decimal


class CheckoutRequest(BaseModel):
    shipping_address_id: int | None = None
    receiver_name: str = Field(min_length=2, max_length=120)
    receiver_phone: str = Field(min_length=8, max_length=20)
    shipping_address_text: str = Field(min_length=4, max_length=400)
    shipping_province: str = Field(min_length=2, max_length=100)
    shipping_lat: float | None = None
    shipping_lng: float | None = None
    coupon_code: str | None = Field(default=None, max_length=40)
    payment_method: PaymentMethod = "COD"
    payment_gateway: PaymentGateway = "COD"
    utm_source: str | None = None
    utm_campaign: str | None = None


class CancelOrderRequest(BaseModel):
    reason: str = Field(default="Cancelled by customer", min_length=2, max_length=255)


class ApplyCouponRequest(BaseModel):
    code: str = Field(min_length=2, max_length=40)


class OrderStatusUpdateRequest(BaseModel):
    status: Literal[
        "PENDING", "CONFIRMED", "PROCESSING", "SHIPPING", "DELIVERED", "CANCELLED"
    ]
    cancel_reason: str | None = Field(default=None, max_length=255)


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name_snapshot: str
    unit_price: Decimal
    quantity: int
    subtotal: Decimal


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    method: str
    gateway: str
    amount: Decimal
    transaction_ref: str | None
    status: str
    checksum_valid: bool
    paid_at: datetime | None


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_code: str
    user_id: int
    receiver_name: str
    receiver_phone: str
    shipping_address_text: str
    shipping_province: str
    shipping_lat: float | None = None
    shipping_lng: float | None = None
    subtotal_amount: Decimal
    discount_amount: Decimal
    shipping_fee: Decimal
    total_amount: Decimal
    status: str
    order_source: str
    utm_source: str | None = None
    utm_campaign: str | None = None
    referrer_user_id: int | None = None
    cancel_reason: str | None = None
    invoice_hash: str | None = None
    reserved_until: datetime | None = None
    created_at: datetime
    items: list[OrderItemOut]
    payment: PaymentOut | None = None
