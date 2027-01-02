"""Cart, Coupon, Order, OrderItem, and Payment ORM models."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Cart(Base):
    __tablename__ = "carts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    items: Mapped[list["CartItem"]] = relationship(
        back_populates="cart", cascade="all, delete-orphan"
    )


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_cart_items_qty_pos"),
        UniqueConstraint("cart_id", "product_id", name="uq_cart_items_cart_product"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    cart_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("carts.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("products.id"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    live_session_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("live_sessions.id"), nullable=True
    )
    unit_price_override: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 0), nullable=True
    )

    cart: Mapped["Cart"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship()  # type: ignore[name-defined]


class Coupon(Base):
    __tablename__ = "coupons"
    __table_args__ = (
        CheckConstraint(
            "discount_type IN ('PERCENT', 'FIXED_AMOUNT')",
            name="ck_coupons_discount_type",
        ),
        CheckConstraint("discount_value > 0", name="ck_coupons_discount_value_pos"),
        CheckConstraint(
            "voucher_type IN ('STANDARD', 'FLASH_LIVE', 'REFERRAL')",
            name="ck_coupons_voucher_type",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    discount_type: Mapped[str] = mapped_column(String(20), nullable=False)
    discount_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    min_order_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 0), nullable=False, default=0, server_default="0"
    )
    max_discount_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 0), nullable=True
    )
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    usage_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100, server_default="100"
    )
    used_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    voucher_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="STANDARD", server_default="STANDARD"
    )
    live_session_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("live_sessions.id"), nullable=True
    )


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'CONFIRMED', 'PROCESSING', 'SHIPPING', 'DELIVERED', 'CANCELLED')",
            name="ck_orders_status",
        ),
        CheckConstraint(
            "order_source IN ('WEB', 'LIVE')",
            name="ck_orders_source",
        ),
        Index(
            "ix_orders_created_source_status",
            "created_at",
            "order_source",
            "status",
        ),
        Index("ix_orders_shipping_province", "shipping_province"),
        Index("ix_orders_utm_source", "utm_source"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=False
    )
    shipping_address_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("addresses.id"), nullable=True
    )
    receiver_name: Mapped[str] = mapped_column(String(120), nullable=False)
    receiver_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    shipping_address_text: Mapped[str] = mapped_column(String(400), nullable=False)
    shipping_province: Mapped[str] = mapped_column(String(100), nullable=False)
    shipping_lat: Mapped[float | None] = mapped_column(Double, nullable=True)
    shipping_lng: Mapped[float | None] = mapped_column(Double, nullable=True)
    coupon_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("coupons.id"), nullable=True
    )
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(12, 0), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 0), nullable=False, default=0, server_default="0"
    )
    shipping_fee: Mapped[Decimal] = mapped_column(
        Numeric(12, 0), nullable=False, default=0, server_default="0"
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 0), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default="PENDING"
    )
    order_source: Mapped[str] = mapped_column(
        String(10), nullable=False, default="WEB", server_default="WEB"
    )
    live_session_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("live_sessions.id"), nullable=True
    )
    utm_source: Mapped[str | None] = mapped_column(String(80), nullable=True)
    utm_campaign: Mapped[str | None] = mapped_column(String(120), nullable=True)
    referrer_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    cancel_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    invoice_hash: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True
    )
    reserved_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )
    payment: Mapped["Payment | None"] = relationship(
        back_populates="order", uselist=False, cascade="all, delete-orphan"
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_order_items_qty_pos"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("products.id"), nullable=False
    )
    product_name_snapshot: Mapped[str] = mapped_column(String(220), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 0), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 0), nullable=False)

    order: Mapped["Order"] = relationship(back_populates="items")


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint(
            "method IN ('COD', 'BANK_TRANSFER', 'E_WALLET')",
            name="ck_payments_method",
        ),
        CheckConstraint(
            "gateway IN ('VNPAY', 'VIETQR', 'COD')",
            name="ck_payments_gateway",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'SUCCESS', 'FAILED')",
            name="ck_payments_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("orders.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    method: Mapped[str] = mapped_column(String(20), nullable=False)
    gateway: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 0), nullable=False)
    transaction_ref: Mapped[str | None] = mapped_column(
        String(80), unique=True, nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default="PENDING"
    )
    checksum_valid: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    order: Mapped["Order"] = relationship(back_populates="payment")
