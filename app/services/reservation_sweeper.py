"""Background sweeper cancelling unpaid LIVE orders after 15-minute stock hold."""

import asyncio
from datetime import datetime, timezone
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import SessionLocal
from app.models import LiveSessionProduct, Order, Product

logger = logging.getLogger(__name__)

EXPIRED_LIVE_CANCEL_REASON = "Quá thời gian giữ hàng 15 phút sau Live"


def release_expired_live_orders(
    db: Session, now: datetime | None = None
) -> int:
    """Cancel expired PENDING LIVE orders and restore warehouse stock + live quota."""
    current = now or datetime.now(timezone.utc)
    stmt = (
        select(Order)
        .options(selectinload(Order.items))
        .where(
            Order.order_source == "LIVE",
            Order.status == "PENDING",
            Order.reserved_until.is_not(None),
            Order.reserved_until <= current,
        )
        .with_for_update(skip_locked=True)
    )
    expired_orders = list(db.scalars(stmt).all())
    if not expired_orders:
        return 0

    for order in expired_orders:
        product_ids = sorted({item.product_id for item in order.items})
        locked_products = {
            p.id: p
            for p in db.scalars(
                select(Product)
                .where(Product.id.in_(product_ids))
                .order_by(Product.id.asc())
                .with_for_update()
            ).all()
        }

        for item in order.items:
            product = locked_products.get(item.product_id)
            if product is not None:
                product.stock_quantity += item.quantity

            if order.live_session_id is not None:
                lsp = db.scalar(
                    select(LiveSessionProduct)
                    .where(
                        LiveSessionProduct.live_session_id == order.live_session_id,
                        LiveSessionProduct.product_id == item.product_id,
                    )
                    .with_for_update()
                )
                if lsp is not None:
                    lsp.sold_in_live = max(0, lsp.sold_in_live - item.quantity)

        order.status = "CANCELLED"
        order.cancel_reason = EXPIRED_LIVE_CANCEL_REASON

    db.commit()
    return len(expired_orders)


async def reservation_sweeper_loop(interval_seconds: int = 60) -> None:
    """Periodically sweep expired unpaid LIVE reservations until cancelled."""
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            with SessionLocal() as db:
                released = release_expired_live_orders(db)
                if released:
                    logger.info("Released %d expired live reservation(s).", released)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Error while sweeping expired live reservations.")
