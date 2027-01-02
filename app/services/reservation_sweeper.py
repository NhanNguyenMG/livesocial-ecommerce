"""Background sweeper cancelling unpaid LIVE orders after 15-minute stock hold."""

import asyncio
from datetime import datetime, timezone
import logging

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.repositories import livestream_repo, order_repo

logger = logging.getLogger(__name__)

EXPIRED_LIVE_CANCEL_REASON = "Quá thời gian giữ hàng 15 phút sau Live"


def release_expired_live_orders(
    db: Session, now: datetime | None = None
) -> int:
    """Cancel expired PENDING LIVE orders and restore warehouse stock + live quota."""
    current = now or datetime.now(timezone.utc)
    expired_orders = order_repo.list_expired_live_orders_for_update(db, current)
    if not expired_orders:
        return 0

    for order in expired_orders:
        product_ids = [item.product_id for item in order.items]
        locked_products = order_repo.lock_products_for_update(db, product_ids)

        for item in order.items:
            product = locked_products.get(item.product_id)
            if product is not None:
                product.stock_quantity += item.quantity

            if order.live_session_id is not None:
                lsp = livestream_repo.lock_session_product(
                    db, order.live_session_id, item.product_id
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
