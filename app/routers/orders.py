"""Shopping cart, coupon validation, checkout, and order management REST endpoints."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models import User
from app.repositories import user_repo
from app.schemas.order import (
    ApplyCouponRequest,
    CancelOrderRequest,
    CartItemAdd,
    CartItemUpdate,
    CartOut,
    CheckoutRequest,
    CouponValidateOut,
    CouponValidateRequest,
    OrderOut,
    OrderStatusUpdateRequest,
)
from app.services import order_service

router = APIRouter(tags=["Cart & Orders"])


def _extract_client_ip(request: Request) -> str:
    return request.client.host if request.client else "127.0.0.1"


def _resolve_valid_referrer_id(
    db: Session, raw_ref: str | None, buyer_id: int
) -> int | None:
    if not raw_ref or not raw_ref.isdigit():
        return None
    ref_id = int(raw_ref)
    if ref_id == buyer_id:
        return None
    return ref_id if user_repo.get_user_by_id(db, ref_id) is not None else None


@router.get("/api/cart", response_model=CartOut)
def get_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return order_service.get_cart(db, current_user)


@router.post("/api/cart/items", response_model=CartOut)
def add_cart_item(
    payload: CartItemAdd,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return order_service.add_to_cart(db, current_user, payload)


@router.patch("/api/cart/items/{item_id}", response_model=CartOut)
def update_cart_item(
    item_id: int,
    payload: CartItemUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return order_service.update_cart_item(db, current_user, item_id, payload)


@router.delete("/api/cart/items/{item_id}", response_model=CartOut)
def delete_cart_item(
    item_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return order_service.remove_cart_item(db, current_user, item_id)


@router.post("/api/coupons/validate", response_model=CouponValidateOut)
def validate_coupon(
    payload: CouponValidateRequest,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CouponValidateOut:
    return order_service.validate_coupon(db, payload.code, payload.subtotal_amount)


@router.post(
    "/api/orders/checkout",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
)
def checkout_order(
    payload: CheckoutRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    if not payload.utm_source:
        payload.utm_source = request.cookies.get("utm_source")
    if not payload.utm_campaign:
        payload.utm_campaign = request.cookies.get("utm_campaign")
    ref_id = _resolve_valid_referrer_id(
        db, request.cookies.get("referrer_user_id"), current_user.id
    )
    return order_service.checkout_web_order(
        db, current_user, payload, referrer_user_id=ref_id
    )


@router.get("/api/admin/orders", response_model=list[OrderOut])
def admin_list_orders(
    status_filter: str | None = None,
    _: User = Depends(require_roles("ADMIN", "STAFF")),
    db: Session = Depends(get_db),
) -> list[OrderOut]:
    orders = order_service.list_admin_orders(db, status_filter=status_filter)
    return [OrderOut.model_validate(o) for o in orders]


@router.get("/api/orders/{order_code}", response_model=OrderOut)
def get_order(
    order_code: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return order_service.get_order_by_code(db, current_user, order_code)


@router.post("/api/orders/{order_code}/apply-coupon", response_model=OrderOut)
def apply_coupon_to_order(
    order_code: str,
    payload: ApplyCouponRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return order_service.apply_coupon_to_order(
        db, current_user, order_code, payload.code
    )


@router.post("/api/orders/{order_code}/cancel", response_model=OrderOut)
def cancel_order(
    order_code: str,
    payload: CancelOrderRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return order_service.cancel_order(
        db,
        current_user,
        order_code,
        payload.reason,
        client_ip=_extract_client_ip(request),
    )


@router.patch("/api/orders/{order_code}/status", response_model=OrderOut)
def update_order_status(
    order_code: str,
    payload: OrderStatusUpdateRequest,
    _: User = Depends(require_roles("ADMIN", "STAFF")),
    db: Session = Depends(get_db),
) -> OrderOut:
    return order_service.update_order_status(
        db, order_code, payload.status, payload.cancel_reason
    )
