"""Payment gateway callbacks (VNPay Sandbox, VietQR HMAC) and PDF invoice endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models import User
from app.repositories import order_repo
from app.schemas.payment import (
    PaymentCreateRequest,
    PaymentResultOut,
    VietqrConfirmRequest,
    VietqrCreateOut,
    VnpayCreateUrlOut,
)
from app.services import invoice_pdf_service, payment_service

router = APIRouter(tags=["Payments & Invoices"])


def _extract_client_ip(request: Request) -> str:
    return request.client.host if request.client else "127.0.0.1"


@router.post("/api/payments/vnpay/create-url", response_model=VnpayCreateUrlOut)
def create_vnpay_url(
    payload: PaymentCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VnpayCreateUrlOut:
    """Create a signed VNPay Sandbox payment URL for a pending order."""
    return payment_service.create_vnpay_payment_url(
        db, current_user, payload.order_code, _extract_client_ip(request)
    )


@router.get("/api/payments/vnpay/return", response_model=PaymentResultOut)
def vnpay_return(
    request: Request,
    db: Session = Depends(get_db),
):
    """Handle VNPay Sandbox return callback and verify HMAC-SHA512 signature."""
    raw_params = dict(request.query_params)
    format_mode = raw_params.pop("format", None)
    result = payment_service.handle_vnpay_return(
        db, raw_params, _extract_client_ip(request)
    )
    accept_header = request.headers.get("accept", "")
    if format_mode == "json" or "application/json" in accept_header:
        return result

    payment_flag = "success" if result.payment_status == "SUCCESS" else "failed"
    return RedirectResponse(
        url=f"/don-hang/{result.order_code}?payment={payment_flag}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/api/payments/vietqr/create", response_model=VietqrCreateOut)
def create_vietqr_payment(
    payload: PaymentCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VietqrCreateOut:
    """Create dynamic VietQR transfer instructions and sandbox HMAC signature."""
    return payment_service.create_vietqr_payment(db, current_user, payload.order_code)


@router.post("/api/payments/vietqr/confirm-sandbox", response_model=PaymentResultOut)
def confirm_vietqr_sandbox(
    payload: VietqrConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> PaymentResultOut:
    """Verify VietQR HMAC-SHA256 callback signature and confirm order payment."""
    return payment_service.confirm_vietqr_sandbox(
        db, payload, _extract_client_ip(request)
    )


@router.get("/api/orders/{order_code}/invoice.pdf")
def download_invoice_pdf(
    order_code: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Render and stream an authentic PDF invoice with verification QR code."""
    order = order_repo.get_order_by_code(db, order_code)
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )
    if order.user_id != current_user.id and current_user.role not in ("ADMIN", "STAFF"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this invoice",
        )

    pdf_bytes = invoice_pdf_service.generate_invoice_pdf_bytes(
        db, order, settings.base_url
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="invoice-{order_code}.pdf"'
        },
    )
