"""Pydantic v2 schemas for livestream sessions, Host actions, and live orders."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LiveSessionProductOut(BaseModel):
    id: int
    product_id: int
    live_code: str
    name: str
    slug: str
    regular_price: Decimal
    live_price: Decimal
    stock_quantity: int
    live_quota: int
    sold_in_live: int
    remaining_live_quota: int
    image_url: str | None = None


class LiveCommentOut(BaseModel):
    id: int
    user_id: int
    user_name: str
    content: str
    is_order_syntax: bool
    parsed_live_code: str | None = None
    parsed_qty: int | None = None
    parsed_order_id: int | None = None
    created_at: datetime


class FlashVoucherOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    discount_type: str
    discount_value: Decimal
    min_order_amount: Decimal
    max_discount_amount: Decimal | None = None
    start_at: datetime
    end_at: datetime
    usage_limit: int
    used_count: int
    voucher_type: str
    live_session_id: int | None = None


class LiveSessionSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    host_id: int
    title: str
    slug: str
    description: str | None = None
    video_url: str
    thumbnail_url: str | None = None
    status: str
    scheduled_at: datetime
    started_at: datetime | None = None
    ended_at: datetime | None = None
    pinned_product_id: int | None = None
    current_ccv: int = 0


class LiveSessionDetailOut(LiveSessionSummaryOut):
    products: list[LiveSessionProductOut] = Field(default_factory=list)
    pinned_product: LiveSessionProductOut | None = None
    active_flash_voucher: FlashVoucherOut | None = None
    recent_comments: list[LiveCommentOut] = Field(default_factory=list)


class PinProductRequest(BaseModel):
    product_id: int


class FlashVoucherCreateRequest(BaseModel):
    discount_type: Literal["PERCENT", "FIXED_AMOUNT"] = "PERCENT"
    discount_value: Decimal = Field(default=Decimal("15"), gt=0)
    min_order_amount: Decimal = Field(default=Decimal("500000"), ge=0)
    max_discount_amount: Decimal | None = Field(default=Decimal("1500000"), ge=0)
    usage_limit: int = Field(default=50, ge=1, le=500)


class LiveOrderSummaryOut(BaseModel):
    id: int
    order_code: str
    receiver_name: str
    total_amount: Decimal
    status: str
    reserved_until: datetime | None = None
    created_at: datetime
    items_summary: str
