"""Cart, coupon validation, transactional checkout, and order cancellation logic."""

from datetime import datetime, timezone
from decimal import Decimal
import secrets

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security_hardening import check_and_log_suspicious_cancel
from app.models import (
    Cart,
    CartItem,
    Coupon,
    LiveSessionProduct,
    Order,
    OrderItem,
    Payment,
    User,
)
from app.repositories import order_repo
from app.schemas.order import (
    CartItemAdd,
    CartItemOut,
    CartItemUpdate,
    CartOut,
    CheckoutRequest,
    CouponValidateOut,
    OrderOut,
)
from app.services import payment_service, shipping_service

FREE_SHIPPING_THRESHOLD = Decimal("5000000")
DEFAULT_SHIPPING_FEE = Decimal("25000")


def _serialize_cart(cart: Cart) -> CartOut:
    items_out: list[CartItemOut] = []
    subtotal = Decimal("0")
    total_qty = 0

    for item in cart.items:
        unit_price = (
            item.unit_price_override
            if item.unit_price_override is not None
            else item.product.price
        )
        line_total = unit_price * item.quantity
        subtotal += line_total
        total_qty += item.quantity

        img_url = None
        if item.product.images:
            primary = next((i for i in item.product.images if i.is_primary), None)
            img_url = primary.image_url if primary else item.product.images[0].image_url

        items_out.append(
            CartItemOut(
                id=item.id,
                product_id=item.product_id,
                product_name=item.product.name,
                product_slug=item.product.slug,
                live_code=item.product.live_code,
                unit_price=unit_price,
                quantity=item.quantity,
                line_total=line_total,
                stock_quantity=item.product.stock_quantity,
                image_url=img_url,
            )
        )

    return CartOut(items=items_out, total_quantity=total_qty, subtotal=subtotal)


def get_cart(db: Session, user: User) -> CartOut:
    cart = order_repo.get_or_create_cart(db, user.id)
    return _serialize_cart(cart)


def add_to_cart(db: Session, user: User, payload: CartItemAdd) -> CartOut:
    product = order_repo.get_product_by_id(db, payload.product_id)
    if product is None or product.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Product is not available for purchase",
        )

    cart = order_repo.get_or_create_cart(db, user.id)
    existing = next((i for i in cart.items if i.product_id == product.id), None)
    new_qty = (existing.quantity if existing else 0) + payload.quantity

    if new_qty > product.stock_quantity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Requested quantity exceeds available stock",
        )

    if existing:
        existing.quantity = new_qty
    else:
        db.add(CartItem(cart_id=cart.id, product_id=product.id, quantity=payload.quantity))

    db.commit()
    db.expire_all()
    return _serialize_cart(order_repo.get_or_create_cart(db, user.id))


def update_cart_item(
    db: Session, user: User, item_id: int, payload: CartItemUpdate
) -> CartOut:
    cart = order_repo.get_or_create_cart(db, user.id)
    item = next((i for i in cart.items if i.id == item_id), None)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found"
        )
    if item.product.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Product is no longer active",
        )
    if payload.quantity > item.product.stock_quantity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Requested quantity exceeds available stock",
        )

    item.quantity = payload.quantity
    db.commit()
    db.expire_all()
    return _serialize_cart(order_repo.get_or_create_cart(db, user.id))


def remove_cart_item(db: Session, user: User, item_id: int) -> CartOut:
    cart = order_repo.get_or_create_cart(db, user.id)
    item = next((i for i in cart.items if i.id == item_id), None)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found"
        )
    db.delete(item)
    db.commit()
    db.expire_all()
    return _serialize_cart(order_repo.get_or_create_cart(db, user.id))


def _evaluate_coupon(coupon: Coupon | None, subtotal: Decimal) -> Decimal:
    now = datetime.now(timezone.utc)
    if coupon is None or not coupon.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Coupon code is invalid"
        )
    if now < coupon.start_at or now > coupon.end_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Coupon is expired or not yet active",
        )
    if coupon.used_count >= coupon.usage_limit:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Coupon usage limit has been reached",
        )
    if subtotal < coupon.min_order_amount:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Order subtotal does not meet coupon minimum requirement",
        )

    if coupon.discount_type == "PERCENT":
        discount = (subtotal * coupon.discount_value / Decimal("100")).quantize(
            Decimal("1")
        )
        if coupon.max_discount_amount is not None:
            discount = min(discount, coupon.max_discount_amount)
    else:
        discount = coupon.discount_value.quantize(Decimal("1"))

    return min(discount, subtotal)


def validate_coupon(
    db: Session, code: str, subtotal_amount: Decimal
) -> CouponValidateOut:
    coupon = order_repo.get_coupon_by_code(db, code)
    discount = _evaluate_coupon(coupon, subtotal_amount)
    assert coupon is not None
    return CouponValidateOut(
        valid=True,
        code=coupon.code,
        voucher_type=coupon.voucher_type,
        discount_amount=discount,
        final_subtotal=subtotal_amount - discount,
    )


def _generate_order_code() -> str:
    date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"ORD-{date_part}-{secrets.token_hex(3).upper()}"


def checkout_web_order(
    db: Session,
    user: User,
    payload: CheckoutRequest,
    *,
    referrer_user_id: int | None = None,
) -> OrderOut:
    cart = order_repo.get_or_create_cart(db, user.id)
    if not cart.items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Shopping cart is empty"
        )

    try:
        product_ids = [item.product_id for item in cart.items]
        locked_products = order_repo.lock_products_for_update(db, product_ids)

        subtotal = Decimal("0")
        order_items: list[OrderItem] = []

        for item in cart.items:
            product = locked_products.get(item.product_id)
            if product is None or product.status != "ACTIVE":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Product ID {item.product_id} is no longer available",
                )
            if product.stock_quantity < item.quantity:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Insufficient stock for product {product.live_code}",
                )

            unit_price = (
                item.unit_price_override
                if item.unit_price_override is not None
                else product.price
            )
            line_subtotal = unit_price * item.quantity
            subtotal += line_subtotal

            product.stock_quantity -= item.quantity
            order_items.append(
                OrderItem(
                    product_id=product.id,
                    product_name_snapshot=product.name,
                    unit_price=unit_price,
                    quantity=item.quantity,
                    subtotal=line_subtotal,
                )
            )

        discount_amount = Decimal("0")
        coupon_obj: Coupon | None = None
        if payload.coupon_code:
            coupon_obj = order_repo.get_coupon_by_code(
                db, payload.coupon_code, for_update=True
            )
            discount_amount = _evaluate_coupon(coupon_obj, subtotal)
            assert coupon_obj is not None
            coupon_obj.used_count += 1

        if payload.shipping_lat is not None and payload.shipping_lng is not None:
            ship_est = shipping_service.estimate_shipping(
                payload.shipping_lat,
                payload.shipping_lng,
                subtotal,
                use_osrm=False,
            )
            shipping_fee = Decimal(str(ship_est["shipping_fee"]))
        else:
            shipping_fee = (
                Decimal("0")
                if subtotal >= FREE_SHIPPING_THRESHOLD
                else DEFAULT_SHIPPING_FEE
            )
        total_amount = max(Decimal("0"), subtotal - discount_amount + shipping_fee)

        order = Order(
            order_code=_generate_order_code(),
            user_id=user.id,
            shipping_address_id=payload.shipping_address_id,
            receiver_name=payload.receiver_name.strip(),
            receiver_phone=payload.receiver_phone.strip(),
            shipping_address_text=payload.shipping_address_text.strip(),
            shipping_province=payload.shipping_province.strip(),
            shipping_lat=payload.shipping_lat,
            shipping_lng=payload.shipping_lng,
            coupon_id=coupon_obj.id if coupon_obj else None,
            subtotal_amount=subtotal,
            discount_amount=discount_amount,
            shipping_fee=shipping_fee,
            total_amount=total_amount,
            status="PENDING",
            order_source="WEB",
            utm_source=payload.utm_source,
            utm_campaign=payload.utm_campaign,
            referrer_user_id=referrer_user_id,
            items=order_items,
        )
        db.add(order)
        db.flush()

        payment = Payment(
            order_id=order.id,
            method=payload.payment_method,
            gateway=payload.payment_gateway,
            amount=total_amount,
            status="PENDING",
            checksum_valid=True,
        )
        db.add(payment)

        db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    created = order_repo.get_order_by_code(db, order.order_code)
    assert created is not None
    return OrderOut.model_validate(created)


def get_order_by_code(db: Session, user: User, order_code: str) -> OrderOut:
    order = order_repo.get_order_by_code(db, order_code)
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Order not found"
        )
    if order.user_id != user.id and user.role not in ("ADMIN", "STAFF"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view this order",
        )
    return OrderOut.model_validate(order)


def apply_coupon_to_order(
    db: Session, user: User, order_code: str, coupon_code: str
) -> OrderOut:
    """Apply a valid coupon or 5-minute Flash Voucher to an existing PENDING order."""
    order = order_repo.get_order_by_code(db, order_code)
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Order not found"
        )
    if order.user_id != user.id and user.role not in ("ADMIN", "STAFF"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to modify this order",
        )
    if order.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Coupons can only be applied to PENDING orders",
        )

    coupon_obj = order_repo.get_coupon_by_code(db, coupon_code, for_update=True)
    discount = _evaluate_coupon(coupon_obj, order.subtotal_amount)
    assert coupon_obj is not None
    if coupon_obj.voucher_type == "FLASH_LIVE" and coupon_obj.live_session_id is not None:
        if order.live_session_id != coupon_obj.live_session_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This Flash Voucher is only valid for its live session orders",
            )

    if order.coupon_id != coupon_obj.id:
        coupon_obj.used_count += 1
        order.coupon_id = coupon_obj.id

    order.discount_amount = discount
    order.total_amount = max(
        Decimal("0"), order.subtotal_amount - discount + order.shipping_fee
    )
    if order.payment is not None:
        order.payment.amount = order.total_amount
    db.commit()

    refreshed = order_repo.get_order_by_code(db, order.order_code)
    assert refreshed is not None
    return OrderOut.model_validate(refreshed)


def cancel_order(
    db: Session,
    user: User,
    order_code: str,
    reason: str,
    *,
    client_ip: str = "127.0.0.1",
) -> OrderOut:
    order = order_repo.get_order_by_code(db, order_code)
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Order not found"
        )
    if order.user_id != user.id and user.role not in ("ADMIN", "STAFF"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to cancel this order",
        )
    if order.status not in ("PENDING", "CONFIRMED"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PENDING or CONFIRMED orders can be cancelled",
        )

    product_ids = [item.product_id for item in order.items]
    locked_products = order_repo.lock_products_for_update(db, product_ids)
    for item in order.items:
        product = locked_products.get(item.product_id)
        if product is not None:
            product.stock_quantity += item.quantity
        if order.order_source == "LIVE" and order.live_session_id is not None:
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
    order.cancel_reason = reason.strip()
    db.commit()

    if order.order_source == "LIVE":
        check_and_log_suspicious_cancel(
            db, user_id=order.user_id, client_ip=client_ip
        )

    refreshed = order_repo.get_order_by_code(db, order.order_code)
    assert refreshed is not None
    return OrderOut.model_validate(refreshed)


def list_admin_orders(
    db: Session, *, status_filter: str | None = None, limit: int = 100
) -> list[Order]:
    return order_repo.list_admin_orders(
        db, status_filter=status_filter, limit=limit
    )


def update_order_status(
    db: Session,
    order_code: str,
    new_status: str,
    cancel_reason: str | None = None,
) -> OrderOut:
    """Admin/Staff transition of order lifecycle status with stock/invoice sync."""
    order = order_repo.get_order_by_code(db, order_code)
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Order not found"
        )

    prev_status = order.status
    target = new_status.strip().upper()
    if prev_status == target:
        return OrderOut.model_validate(order)

    if target == "CANCELLED" and prev_status != "CANCELLED":
        product_ids = [item.product_id for item in order.items]
        locked_products = order_repo.lock_products_for_update(db, product_ids)
        for item in order.items:
            product = locked_products.get(item.product_id)
            if product is not None:
                product.stock_quantity += item.quantity
            if order.order_source == "LIVE" and order.live_session_id is not None:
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
        order.cancel_reason = cancel_reason or "Cancelled by Staff/Admin"

    if target in ("CONFIRMED", "PROCESSING", "SHIPPING", "DELIVERED"):
        paid_at = (
            order.payment.paid_at
            if order.payment and order.payment.paid_at
            else datetime.now(timezone.utc)
        )
        if order.invoice_hash is None:
            order.invoice_hash = payment_service.compute_invoice_hash(
                order.order_code, order.total_amount, paid_at, settings.secret_key
            )
        if order.payment is not None and order.payment.status == "PENDING":
            order.payment.status = "SUCCESS"
            order.payment.checksum_valid = True
            order.payment.paid_at = paid_at

    order.status = target
    db.commit()
    refreshed = order_repo.get_order_by_code(db, order.order_code)
    assert refreshed is not None
    return OrderOut.model_validate(refreshed)
