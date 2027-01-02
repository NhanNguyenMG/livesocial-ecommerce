"""Livestream ORM models: LiveSession, LiveSessionProduct, LiveComment, LiveMetricPerMinute."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class LiveSession(Base):
    __tablename__ = "live_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('SCHEDULED', 'LIVE', 'ENDED')",
            name="ck_live_sessions_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    host_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    slug: Mapped[str] = mapped_column(String(240), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    video_url: Mapped[str] = mapped_column(String(500), nullable=False)
    thumbnail_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="SCHEDULED", server_default="SCHEDULED"
    )
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    pinned_product_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("products.id"), nullable=True
    )

    session_products: Mapped[list["LiveSessionProduct"]] = relationship(
        back_populates="live_session", cascade="all, delete-orphan"
    )
    comments: Mapped[list["LiveComment"]] = relationship(
        back_populates="live_session", cascade="all, delete-orphan"
    )
    metrics: Mapped[list["LiveMetricPerMinute"]] = relationship(
        back_populates="live_session", cascade="all, delete-orphan"
    )


class LiveSessionProduct(Base):
    __tablename__ = "live_session_products"
    __table_args__ = (
        CheckConstraint("live_quota >= 0", name="ck_live_session_products_quota"),
        UniqueConstraint(
            "live_session_id", "product_id", name="uq_live_session_product"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    live_session_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("live_sessions.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("products.id"), nullable=False
    )
    live_price: Mapped[Decimal] = mapped_column(Numeric(12, 0), nullable=False)
    live_quota: Mapped[int] = mapped_column(Integer, nullable=False)
    sold_in_live: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )

    live_session: Mapped["LiveSession"] = relationship(back_populates="session_products")


class LiveComment(Base):
    __tablename__ = "live_comments"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    live_session_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("live_sessions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=False
    )
    content: Mapped[str] = mapped_column(String(500), nullable=False)
    is_order_syntax: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    parsed_live_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    parsed_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parsed_order_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("orders.id"), nullable=True
    )
    is_flagged_spam: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    live_session: Mapped["LiveSession"] = relationship(back_populates="comments")


class LiveMetricPerMinute(Base):
    __tablename__ = "live_metrics_per_minute"
    __table_args__ = (
        UniqueConstraint(
            "live_session_id", "recorded_minute", name="uq_live_metric_minute"
        ),
        Index(
            "ix_live_metrics_session_minute", "live_session_id", "recorded_minute"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    live_session_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("live_sessions.id", ondelete="CASCADE"), nullable=False
    )
    recorded_minute: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    ccv_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    comment_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    order_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    revenue_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 0), nullable=False, default=0, server_default="0"
    )

    live_session: Mapped["LiveSession"] = relationship(back_populates="metrics")
