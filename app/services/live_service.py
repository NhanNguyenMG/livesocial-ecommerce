"""Livestream lifecycle, product pinning, 5-minute Flash Voucher, and query service."""

from datetime import datetime, timedelta, timezone
import secrets

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.websocket_manager import live_room_manager
from app.models import Coupon, LiveSession, LiveSessionProduct, Product
from app.repositories import livestream_repo
from app.services import email_service
from app.schemas.livestream import (
    FlashVoucherCreateRequest,
    FlashVoucherOut,
    LiveCommentOut,
    LiveOrderSummaryOut,
    LiveSessionDetailOut,
    LiveSessionProductOut,
    LiveSessionSummaryOut,
)

FLASH_VOUCHER_DURATION_MINUTES = 5


def _primary_image(product: Product) -> str | None:
    if not product.images:
        return None
    for img in product.images:
        if img.is_primary:
            return img.image_url
    return product.images[0].image_url


def _serialize_session_product(
    lsp: LiveSessionProduct, product: Product
) -> LiveSessionProductOut:
    return LiveSessionProductOut(
        id=lsp.id,
        product_id=product.id,
        live_code=product.live_code,
        name=product.name,
        slug=product.slug,
        regular_price=product.price,
        live_price=lsp.live_price,
        stock_quantity=product.stock_quantity,
        live_quota=lsp.live_quota,
        sold_in_live=lsp.sold_in_live,
        remaining_live_quota=max(0, lsp.live_quota - lsp.sold_in_live),
        image_url=_primary_image(product),
    )


def _serialize_summary(session: LiveSession) -> LiveSessionSummaryOut:
    data = LiveSessionSummaryOut.model_validate(session)
    data.current_ccv = live_room_manager.get_ccv(session.id)
    return data


def list_sessions(db: Session) -> list[LiveSessionSummaryOut]:
    return [_serialize_summary(s) for s in livestream_repo.list_live_sessions(db)]


def get_upcoming_session(db: Session) -> LiveSession | None:
    return livestream_repo.get_upcoming_session(db)


def get_session_by_id_or_none(db: Session, session_id: int) -> LiveSession | None:
    return livestream_repo.get_session_by_id(db, session_id)


def _build_detail(db: Session, session: LiveSession) -> LiveSessionDetailOut:
    prod_rows = livestream_repo.get_session_products_with_details(db, session.id)
    products_out = [_serialize_session_product(lsp, p) for lsp, p in prod_rows]
    pinned = next(
        (p for p in products_out if p.product_id == session.pinned_product_id),
        None,
    )
    voucher = livestream_repo.get_active_flash_voucher(db, session.id)
    comment_rows = livestream_repo.get_recent_comments(db, session.id, limit=40)
    comments_out = [
        LiveCommentOut(
            id=c.id,
            user_id=c.user_id,
            user_name=user_name,
            content=c.content,
            is_order_syntax=c.is_order_syntax,
            parsed_live_code=c.parsed_live_code,
            parsed_qty=c.parsed_qty,
            parsed_order_id=c.parsed_order_id,
            created_at=c.created_at,
        )
        for c, user_name in comment_rows
    ]
    return LiveSessionDetailOut(
        id=session.id,
        host_id=session.host_id,
        title=session.title,
        slug=session.slug,
        description=session.description,
        video_url=session.video_url,
        thumbnail_url=session.thumbnail_url,
        status=session.status,
        scheduled_at=session.scheduled_at,
        started_at=session.started_at,
        ended_at=session.ended_at,
        pinned_product_id=session.pinned_product_id,
        current_ccv=live_room_manager.get_ccv(session.id),
        products=products_out,
        pinned_product=pinned,
        active_flash_voucher=(
            FlashVoucherOut.model_validate(voucher) if voucher else None
        ),
        recent_comments=comments_out,
    )


def get_session_detail_by_id(db: Session, session_id: int) -> LiveSessionDetailOut:
    session = livestream_repo.get_session_by_id(db, session_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Live session not found"
        )
    return _build_detail(db, session)


def get_session_detail_by_slug(db: Session, slug: str) -> LiveSessionDetailOut:
    session = livestream_repo.get_session_by_slug(db, slug)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Live session not found"
        )
    return _build_detail(db, session)


def start_session(db: Session, session_id: int) -> LiveSessionSummaryOut:
    session = livestream_repo.get_session_by_id(db, session_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Live session not found"
        )
    if session.status == "ENDED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ended live session cannot be restarted",
        )
    session.status = "LIVE"
    if session.started_at is None:
        session.started_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(session)
    return _serialize_summary(session)


def start_session_with_reminders(
    db: Session, session_id: int, base_url: str
) -> LiveSessionSummaryOut:
    """Transition a live session to LIVE and notify registered email reminders."""
    summary = start_session(db, session_id)
    session_orm = livestream_repo.get_session_by_id(db, session_id)
    if session_orm is not None:
        email_service.notify_live_reminders(db, session_orm, base_url)
    return summary


def end_session(db: Session, session_id: int) -> LiveSessionSummaryOut:
    session = livestream_repo.get_session_by_id(db, session_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Live session not found"
        )
    session.status = "ENDED"
    session.ended_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(session)
    return _serialize_summary(session)


def pin_product(
    db: Session, session_id: int, product_id: int
) -> tuple[LiveSessionSummaryOut, LiveSessionProductOut]:
    session = livestream_repo.get_session_by_id(db, session_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Live session not found"
        )
    prod_rows = livestream_repo.get_session_products_with_details(db, session_id)
    matched = next(
        ((lsp, prod) for lsp, prod in prod_rows if prod.id == product_id), None
    )
    if matched is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Product is not attached to this live session",
        )

    session.pinned_product_id = product_id
    db.commit()
    db.refresh(session)
    return _serialize_summary(session), _serialize_session_product(*matched)


def create_flash_voucher_5min(
    db: Session, session_id: int, payload: FlashVoucherCreateRequest
) -> FlashVoucherOut:
    session = livestream_repo.get_session_by_id(db, session_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Live session not found"
        )
    if session.status != "LIVE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Flash voucher can only be triggered during an active LIVE session",
        )

    now = datetime.now(timezone.utc)
    code = f"LIVE5P-{secrets.token_hex(2).upper()}"
    coupon = Coupon(
        code=code,
        discount_type=payload.discount_type,
        discount_value=payload.discount_value,
        min_order_amount=payload.min_order_amount,
        max_discount_amount=payload.max_discount_amount,
        start_at=now,
        end_at=now + timedelta(minutes=FLASH_VOUCHER_DURATION_MINUTES),
        usage_limit=payload.usage_limit,
        used_count=0,
        is_active=True,
        voucher_type="FLASH_LIVE",
        live_session_id=session_id,
    )
    db.add(coupon)
    db.commit()
    db.refresh(coupon)
    return FlashVoucherOut.model_validate(coupon)


def list_session_orders(
    db: Session, session_id: int
) -> list[LiveOrderSummaryOut]:
    orders = livestream_repo.list_live_session_orders(db, session_id)
    result: list[LiveOrderSummaryOut] = []
    for o in orders:
        summary = ", ".join(
            f"{item.product_name_snapshot} x{item.quantity}" for item in o.items
        )
        result.append(
            LiveOrderSummaryOut(
                id=o.id,
                order_code=o.order_code,
                receiver_name=o.receiver_name,
                total_amount=o.total_amount,
                status=o.status,
                reserved_until=o.reserved_until,
                created_at=o.created_at,
                items_summary=summary,
            )
        )
    return result
