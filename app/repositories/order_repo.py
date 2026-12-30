"""Database repository for carts, coupons, orders, and locked product queries."""

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import Cart, CartItem, Coupon, Order, Product


def get_or_create_cart(db: Session, user_id: int) -> Cart:
    stmt = (
        select(Cart)
        .options(
            selectinload(Cart.items)
            .joinedload(CartItem.product)
            .selectinload(Product.images)
        )
        .where(Cart.user_id == user_id)
    )
    cart = db.scalar(stmt)
    if cart is None:
        cart = Cart(user_id=user_id)
        db.add(cart)
        db.commit()
        db.refresh(cart)
        cart = db.scalar(stmt)
    assert cart is not None
    return cart


def get_product_by_id(db: Session, product_id: int) -> Product | None:
    return db.scalar(select(Product).where(Product.id == product_id))


def lock_products_for_update(db: Session, product_ids: list[int]) -> dict[int, Product]:
    """Acquire PostgreSQL row locks in sorted ID order to avoid deadlocks."""
    sorted_ids = sorted(set(product_ids))
    stmt = (
        select(Product)
        .where(Product.id.in_(sorted_ids))
        .order_by(Product.id.asc())
        .with_for_update()
    )
    locked = list(db.scalars(stmt).all())
    return {p.id: p for p in locked}


def get_coupon_by_code(
    db: Session, code: str, *, for_update: bool = False
) -> Coupon | None:
    stmt = select(Coupon).where(Coupon.code == code.strip().upper())
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_order_by_code(db: Session, order_code: str) -> Order | None:
    stmt = (
        select(Order)
        .options(selectinload(Order.items), joinedload(Order.payment))
        .where(Order.order_code == order_code)
    )
    return db.scalar(stmt)


def list_user_orders(db: Session, user_id: int) -> list[Order]:
    stmt = (
        select(Order)
        .options(selectinload(Order.items), joinedload(Order.payment))
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
    )
    return list(db.scalars(stmt).all())


def list_admin_orders(
    db: Session, *, status_filter: str | None = None, limit: int = 100
) -> list[Order]:
    stmt = (
        select(Order)
        .options(selectinload(Order.items), joinedload(Order.payment))
        .order_by(Order.created_at.desc())
    )
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(Order.status == status_filter.strip().upper())
    return list(db.scalars(stmt.limit(limit)).all())


def clear_cart_items(db: Session, cart_id: int) -> None:
    db.execute(delete(CartItem).where(CartItem.cart_id == cart_id))


def list_expired_live_orders_for_update(
    db: Session, cutoff: datetime
) -> list[Order]:
    stmt = (
        select(Order)
        .options(selectinload(Order.items))
        .where(
            Order.order_source == "LIVE",
            Order.status == "PENDING",
            Order.reserved_until.is_not(None),
            Order.reserved_until <= cutoff,
        )
        .with_for_update(skip_locked=True)
    )
    return list(db.scalars(stmt).all())


def count_recent_cancelled_live_orders(
    db: Session, *, user_id: int, since: datetime
) -> int:
    """Count LIVE orders cancelled by a user on or after the given UTC timestamp."""
    return int(
        db.scalar(
            select(func.count(Order.id)).where(
                Order.user_id == user_id,
                Order.order_source == "LIVE",
                Order.status == "CANCELLED",
                Order.updated_at >= since,
            )
        )
        or 0
    )
