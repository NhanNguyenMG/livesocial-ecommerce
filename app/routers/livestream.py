"""Livestream REST APIs (Host controls) and real-time WebSocket endpoint."""

import asyncio

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import decode_access_token, require_roles
from app.core.websocket_manager import comment_rate_limiter, live_room_manager
from app.models import User
from app.repositories import livestream_repo, user_repo
from app.schemas.livestream import (
    FlashVoucherCreateRequest,
    FlashVoucherOut,
    LiveOrderSummaryOut,
    LiveSessionDetailOut,
    LiveSessionSummaryOut,
    PinProductRequest,
)
from app.services import email_service, live_order_parser, live_service

router = APIRouter(tags=["Livestream"])


@router.get("/api/live", response_model=list[LiveSessionSummaryOut])
def list_live_sessions(db: Session = Depends(get_db)) -> list[LiveSessionSummaryOut]:
    return live_service.list_sessions(db)


@router.get("/api/live/{session_id}", response_model=LiveSessionDetailOut)
def get_live_session(
    session_id: int, db: Session = Depends(get_db)
) -> LiveSessionDetailOut:
    return live_service.get_session_detail_by_id(db, session_id)


@router.get("/api/live/{session_id}/orders", response_model=list[LiveOrderSummaryOut])
def get_live_session_orders(
    session_id: int,
    _: User = Depends(require_roles("HOST", "ADMIN", "STAFF")),
    db: Session = Depends(get_db),
) -> list[LiveOrderSummaryOut]:
    return live_service.list_session_orders(db, session_id)


@router.post("/api/live/{session_id}/start", response_model=LiveSessionSummaryOut)
async def start_live_session(
    session_id: int,
    _: User = Depends(require_roles("HOST", "ADMIN")),
    db: Session = Depends(get_db),
) -> LiveSessionSummaryOut:
    summary = live_service.start_session(db, session_id)
    session_orm = livestream_repo.get_session_by_id(db, session_id)
    if session_orm is not None:
        email_service.notify_live_reminders(db, session_orm, settings.base_url)
    await live_room_manager.broadcast(
        session_id, {"type": "session_status", "status": summary.status}
    )
    return summary


@router.post("/api/live/{session_id}/end", response_model=LiveSessionSummaryOut)
async def end_live_session(
    session_id: int,
    _: User = Depends(require_roles("HOST", "ADMIN")),
    db: Session = Depends(get_db),
) -> LiveSessionSummaryOut:
    summary = live_service.end_session(db, session_id)
    await live_room_manager.broadcast(
        session_id, {"type": "session_status", "status": summary.status}
    )
    return summary


@router.post("/api/live/{session_id}/pin-product", response_model=LiveSessionSummaryOut)
async def pin_live_product(
    session_id: int,
    payload: PinProductRequest,
    _: User = Depends(require_roles("HOST", "ADMIN")),
    db: Session = Depends(get_db),
) -> LiveSessionSummaryOut:
    summary, pinned = live_service.pin_product(db, session_id, payload.product_id)
    await live_room_manager.broadcast(
        session_id,
        {
            "type": "product_pinned",
            "product": {
                "id": pinned.product_id,
                "live_code": pinned.live_code,
                "name": pinned.name,
                "slug": pinned.slug,
                "live_price": int(pinned.live_price),
                "regular_price": int(pinned.regular_price),
                "stock_quantity": pinned.stock_quantity,
                "remaining_live_quota": pinned.remaining_live_quota,
                "image_url": pinned.image_url,
            },
        },
    )
    return summary


@router.post(
    "/api/live/{session_id}/flash-voucher",
    response_model=FlashVoucherOut,
    status_code=status.HTTP_201_CREATED,
)
async def trigger_flash_voucher(
    session_id: int,
    payload: FlashVoucherCreateRequest,
    _: User = Depends(require_roles("HOST", "ADMIN")),
    db: Session = Depends(get_db),
) -> FlashVoucherOut:
    voucher = live_service.create_flash_voucher_5min(db, session_id, payload)
    await live_room_manager.broadcast(
        session_id,
        {
            "type": "flash_voucher",
            "code": voucher.code,
            "discount_value": float(voucher.discount_value),
            "discount_type": voucher.discount_type,
            "expires_at": voucher.end_at.isoformat(),
        },
    )
    return voucher


def _resolve_ws_user(websocket: WebSocket, db: Session) -> User | None:
    token = websocket.cookies.get(settings.cookie_name)
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        return None
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError):
        return None
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None or user.status != "ACTIVE":
        return None
    return user


@router.websocket("/ws/live/{session_id}")
async def live_room_websocket(
    websocket: WebSocket,
    session_id: int,
    db: Session = Depends(get_db),
) -> None:
    session = livestream_repo.get_session_by_id(db, session_id)
    if session is None:
        await websocket.close(code=1008)
        return

    user = _resolve_ws_user(websocket, db)
    client_ip = websocket.client.host if websocket.client else "127.0.0.1"

    # Exclude the session host from viewer CCV and deduplicate multiple tabs per viewer
    if user is not None and (user.id == session.host_id or user.role == "HOST"):
        viewer_key: str | None = None
    elif user is not None:
        viewer_key = f"user:{user.id}"
    else:
        anon_cookie = websocket.cookies.get("live_viewer_id")
        viewer_key = f"anon:{anon_cookie}" if anon_cookie else f"anon:{id(websocket)}"

    ccv = await live_room_manager.connect(
        session_id, websocket, viewer_key=viewer_key
    )

    await live_room_manager.broadcast(
        session_id,
        {"type": "ccv_update", "ccv": ccv, "minute_revenue": 0},
    )

    try:
        while True:
            data = await websocket.receive_json()
            if data.get("type") != "chat_comment":
                continue

            if user is None:
                await live_room_manager.send_personal(
                    websocket,
                    {
                        "type": "order_error",
                        "message": "Vui lòng đăng nhập để bình luận và chốt đơn trên Livestream.",
                    },
                )
                continue

            raw_content = str(data.get("content") or "").strip()
            if not raw_content:
                continue

            rate_key = f"live:{session_id}:user:{user.id}"
            if not comment_rate_limiter.allow(rate_key):
                live_order_parser.record_spam_comment_violation(
                    db,
                    session_id=session_id,
                    user=user,
                    raw_content=raw_content,
                    client_ip=client_ip,
                )
                await live_room_manager.send_personal(
                    websocket,
                    {
                        "type": "order_error",
                        "message": "Bạn bình luận quá nhanh (tối đa 5 bình luận / 10 giây). Vui lòng chờ giây lát.",
                    },
                )
                continue

            utm_source = websocket.cookies.get("utm_source")
            utm_campaign = websocket.cookies.get("utm_campaign")
            raw_ref = websocket.cookies.get("referrer_user_id")
            ref_user_id: int | None = None
            if raw_ref and raw_ref.isdigit():
                candidate_ref = int(raw_ref)
                if candidate_ref != user.id and user_repo.get_user_by_id(db, candidate_ref):
                    ref_user_id = candidate_ref
            current_ccv = live_room_manager.get_ccv(session_id)

            result = live_order_parser.process_live_comment_and_order(
                db,
                session_id=session_id,
                user=user,
                raw_content=raw_content,
                client_ip=client_ip,
                ccv_count=current_ccv,
                utm_source=utm_source,
                utm_campaign=utm_campaign,
                referrer_user_id=ref_user_id,
            )

            await live_room_manager.broadcast(
                session_id,
                {
                    "type": "new_comment",
                    "user_name": user.full_name,
                    "content": result.comment.content,
                    "is_order_syntax": result.comment.is_order_syntax,
                    "created_at": result.comment.created_at.isoformat(),
                },
            )

            if result.error_message:
                await live_room_manager.send_personal(
                    websocket,
                    {"type": "order_error", "message": result.error_message},
                )
                continue

            if result.order is not None:
                vietqr_url = (
                    f"https://img.vietqr.io/image/MB-0000000000-compact.png"
                    f"?amount={int(result.order.total_amount)}&addInfo={result.order.order_code}"
                )
                await live_room_manager.send_personal(
                    websocket,
                    {
                        "type": "order_draft_created",
                        "order_code": result.order.order_code,
                        "amount": int(result.order.total_amount),
                        "reserved_until": (
                            result.order.reserved_until.isoformat()
                            if result.order.reserved_until
                            else None
                        ),
                        "vietqr_url": vietqr_url,
                        "checkout_url": f"/don-hang/{result.order.order_code}",
                    },
                )
                await live_room_manager.broadcast(
                    session_id,
                    {
                        "type": "stock_updated",
                        "product_id": result.updated_product_id,
                        "stock_quantity": result.updated_stock_quantity,
                    },
                )
                await live_room_manager.broadcast(
                    session_id,
                    {
                        "type": "ccv_update",
                        "ccv": live_room_manager.get_ccv(session_id),
                        "minute_revenue": int(result.minute_revenue),
                    },
                )
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        before_ccv = live_room_manager.get_ccv(session_id)
        remaining = live_room_manager.disconnect(session_id, websocket)
        if remaining != before_ccv and live_room_manager.has_connections(session_id):
            asyncio.create_task(
                live_room_manager.broadcast(
                    session_id,
                    {"type": "ccv_update", "ccv": remaining, "minute_revenue": 0},
                )
            )
