"""Live comment XSS sanitization, #MUA regex parser, and row-locked auto-checkout service."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re
import secrets

from sqlalchemy.orm import Session

from app.models import LiveComment, Order, OrderItem, Payment, SecurityAuditLog, User
from app.repositories import livestream_repo, user_repo

MUA_ORDER_PATTERN = re.compile(r"^#MUA\s+([A-Z0-9]{3,12})(?:\s+(\d{1,2}))?$")
HTML_TAG_PATTERN = re.compile(r"<[^>]+>")

MAX_LIVE_ORDER_QTY = 5
LIVE_RESERVATION_MINUTES = 15
FREE_SHIPPING_THRESHOLD = Decimal("5000000")
DEFAULT_LIVE_SHIPPING_FEE = Decimal("25000")


@dataclass(frozen=True)
class ParsedOrderCommand:
    live_code: str
    quantity: int
    error: str | None = None


@dataclass
class LiveCommentResult:
    comment: LiveComment
    order: Order | None = None
    updated_product_id: int | None = None
    updated_stock_quantity: int | None = None
    minute_revenue: Decimal = Decimal("0")
    error_message: str | None = None


def sanitize_comment_text(content: str) -> str:
    """Strip HTML tags and normalize surrounding whitespace to mitigate XSS."""
    stripped = HTML_TAG_PATTERN.sub("", content or "")
    return stripped.strip()[:500]


def parse_live_order_syntax(content: str) -> ParsedOrderCommand | None:
    """Parse '#MUA <live_code> [qty]' syntax; return None for normal chat."""
    normalized = " ".join((content or "").strip().upper().split())
    match = MUA_ORDER_PATTERN.match(normalized)
    if not match:
        return None

    live_code = match.group(1)
    raw_qty = match.group(2)
    qty = int(raw_qty) if raw_qty is not None else 1

    if qty < 1 or qty > MAX_LIVE_ORDER_QTY:
        return ParsedOrderCommand(
            live_code=live_code,
            quantity=0,
            error=f"Số lượng chốt trên Live phải từ 1 đến {MAX_LIVE_ORDER_QTY} sản phẩm.",
        )

    return ParsedOrderCommand(live_code=live_code, quantity=qty, error=None)


def _generate_live_order_code(now: datetime) -> str:
    return f"ORD-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"


def record_spam_comment_violation(
    db: Session,
    *,
    session_id: int,
    user: User,
    raw_content: str,
    client_ip: str,
) -> LiveComment:
    """Persist a spam-flagged comment and record a RATE_LIMIT_HIT audit log."""
    cleaned = sanitize_comment_text(raw_content) or "(empty)"
    comment = LiveComment(
        live_session_id=session_id,
        user_id=user.id,
        content=cleaned,
        is_order_syntax=False,
        is_flagged_spam=True,
    )
    audit = SecurityAuditLog(
        user_id=user.id,
        ip_address=client_ip,
        event_category="RATE_LIMIT_HIT",
        severity="MEDIUM",
        details={
            "live_session_id": session_id,
            "reason": "comment_rate_limit_exceeded",
        },
    )
    db.add_all([comment, audit])
    db.commit()
    db.refresh(comment)
    return comment


def process_live_comment_and_order(
    db: Session,
    *,
    session_id: int,
    user: User,
    raw_content: str,
    client_ip: str,
    ccv_count: int = 1,
    utm_source: str | None = None,
    utm_campaign: str | None = None,
    referrer_user_id: int | None = None,
) -> LiveCommentResult:
    """Persist a live comment and, when '#MUA' matches, create a row-locked live order."""
    cleaned = sanitize_comment_text(raw_content)
    if not cleaned:
        raise ValueError("Comment content cannot be empty")

    now = datetime.now(timezone.utc)
    session = livestream_repo.get_session_by_id(db, session_id)
    if session is None:
        raise ValueError("Live session not found")

    parsed = parse_live_order_syntax(cleaned)

    # Regular chat comment (not an order command)
    if parsed is None:
        comment = LiveComment(
            live_session_id=session_id,
            user_id=user.id,
            content=cleaned,
            is_order_syntax=False,
        )
        db.add(comment)
        metric = livestream_repo.upsert_minute_metric(
            db, session_id=session_id, ccv_count=ccv_count, comment_delta=1, now=now
        )
        db.commit()
        db.refresh(comment)
        return LiveCommentResult(comment=comment, minute_revenue=metric.revenue_amount)

    # Syntax matched #MUA but quantity violated bounds
    if parsed.error is not None:
        comment = LiveComment(
            live_session_id=session_id,
            user_id=user.id,
            content=cleaned,
            is_order_syntax=True,
            parsed_live_code=parsed.live_code,
            parsed_qty=0,
        )
        db.add(comment)
        metric = livestream_repo.upsert_minute_metric(
            db, session_id=session_id, ccv_count=ccv_count, comment_delta=1, now=now
        )
        db.commit()
        db.refresh(comment)
        return LiveCommentResult(
            comment=comment,
            minute_revenue=metric.revenue_amount,
            error_message=parsed.error,
        )

    # Guard: session must be actively LIVE to accept auto-orders
    if session.status != "LIVE":
        comment = LiveComment(
            live_session_id=session_id,
            user_id=user.id,
            content=cleaned,
            is_order_syntax=True,
            parsed_live_code=parsed.live_code,
            parsed_qty=parsed.quantity,
        )
        db.add(comment)
        db.commit()
        db.refresh(comment)
        return LiveCommentResult(
            comment=comment,
            error_message="Phiên Livestream hiện chưa phát sóng hoặc đã kết thúc.",
        )

    # Transactional pessimistic row locking (products + live_session_products)
    try:
        product = livestream_repo.lock_product_by_live_code(db, parsed.live_code)
        lsp = (
            livestream_repo.lock_session_product(db, session_id, product.id)
            if product is not None
            else None
        )

        if product is None or product.status != "ACTIVE" or lsp is None:
            comment = LiveComment(
                live_session_id=session_id,
                user_id=user.id,
                content=cleaned,
                is_order_syntax=True,
                parsed_live_code=parsed.live_code,
                parsed_qty=parsed.quantity,
            )
            db.add(comment)
            metric = livestream_repo.upsert_minute_metric(
                db, session_id=session_id, ccv_count=ccv_count, comment_delta=1, now=now
            )
            db.commit()
            db.refresh(comment)
            return LiveCommentResult(
                comment=comment,
                minute_revenue=metric.revenue_amount,
                error_message=f"Sản phẩm {parsed.live_code} không có trong phiên Live này.",
            )

        remaining_live_quota = lsp.live_quota - lsp.sold_in_live
        if product.stock_quantity < parsed.quantity or remaining_live_quota < parsed.quantity:
            comment = LiveComment(
                live_session_id=session_id,
                user_id=user.id,
                content=cleaned,
                is_order_syntax=True,
                parsed_live_code=parsed.live_code,
                parsed_qty=parsed.quantity,
            )
            db.add(comment)
            metric = livestream_repo.upsert_minute_metric(
                db, session_id=session_id, ccv_count=ccv_count, comment_delta=1, now=now
            )
            db.commit()
            db.refresh(comment)
            return LiveCommentResult(
                comment=comment,
                minute_revenue=metric.revenue_amount,
                error_message=f"Sản phẩm {parsed.live_code} đã hết hàng hoặc vượt hạn mức Live.",
            )

        # Deduct warehouse stock and increment live sold counter atomically
        product.stock_quantity -= parsed.quantity
        lsp.sold_in_live += parsed.quantity

        addresses = user_repo.list_user_addresses(db, user.id)
        default_addr = addresses[0] if addresses else None

        unit_price = lsp.live_price
        subtotal = unit_price * parsed.quantity
        shipping_fee = (
            Decimal("0")
            if subtotal >= FREE_SHIPPING_THRESHOLD
            else DEFAULT_LIVE_SHIPPING_FEE
        )
        total_amount = subtotal + shipping_fee

        order = Order(
            order_code=_generate_live_order_code(now),
            user_id=user.id,
            shipping_address_id=default_addr.id if default_addr else None,
            receiver_name=default_addr.receiver_name if default_addr else user.full_name,
            receiver_phone=default_addr.receiver_phone if default_addr else (user.phone or "0900000000"),
            shipping_address_text=(
                f"{default_addr.street_detail}, {default_addr.ward}, {default_addr.district}"
                if default_addr
                else "Cập nhật khi thanh toán"
            ),
            shipping_province=default_addr.province if default_addr else "TP. Hồ Chí Minh",
            shipping_lat=default_addr.latitude if default_addr else None,
            shipping_lng=default_addr.longitude if default_addr else None,
            subtotal_amount=subtotal,
            discount_amount=Decimal("0"),
            shipping_fee=shipping_fee,
            total_amount=total_amount,
            status="PENDING",
            order_source="LIVE",
            live_session_id=session_id,
            utm_source=utm_source,
            utm_campaign=utm_campaign,
            referrer_user_id=referrer_user_id,
            reserved_until=now + timedelta(minutes=LIVE_RESERVATION_MINUTES),
            items=[
                OrderItem(
                    product_id=product.id,
                    product_name_snapshot=product.name,
                    unit_price=unit_price,
                    quantity=parsed.quantity,
                    subtotal=subtotal,
                )
            ],
        )
        db.add(order)
        db.flush()

        db.add(
            Payment(
                order_id=order.id,
                method="BANK_TRANSFER",
                gateway="VIETQR",
                amount=total_amount,
                status="PENDING",
                checksum_valid=True,
            )
        )

        comment = LiveComment(
            live_session_id=session_id,
            user_id=user.id,
            content=cleaned,
            is_order_syntax=True,
            parsed_live_code=parsed.live_code,
            parsed_qty=parsed.quantity,
            parsed_order_id=order.id,
        )
        db.add(comment)

        metric = livestream_repo.upsert_minute_metric(
            db,
            session_id=session_id,
            ccv_count=ccv_count,
            comment_delta=1,
            order_delta=1,
            revenue_delta=subtotal,
            now=now,
        )
        db.commit()
        db.refresh(comment)
        db.refresh(order)

        return LiveCommentResult(
            comment=comment,
            order=order,
            updated_product_id=product.id,
            updated_stock_quantity=product.stock_quantity,
            minute_revenue=metric.revenue_amount,
        )
    except Exception:
        db.rollback()
        raise
