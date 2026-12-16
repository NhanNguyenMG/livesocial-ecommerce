"""ReportLab electronic PDF invoice generation with embedded QR code and verification."""

from datetime import datetime, timezone
from decimal import Decimal
import hmac
from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
import qrcode
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Order
from app.repositories import order_repo
from app.services.payment_service import compute_invoice_hash

ARIAL_REGULAR_PATH = Path(r"C:\Windows\Fonts\arial.ttf")
ARIAL_BOLD_PATH = Path(r"C:\Windows\Fonts\arialbd.ttf")
CONFIRMED_INVOICE_STATUSES = ("CONFIRMED", "PROCESSING", "SHIPPING", "DELIVERED")


def _register_fonts() -> tuple[str, str]:
    """Register Arial TrueType fonts for Unicode Vietnamese names when available."""
    if ARIAL_REGULAR_PATH.exists() and ARIAL_BOLD_PATH.exists():
        try:
            registered = pdfmetrics.getRegisteredFontNames()
            if "Arial" not in registered:
                pdfmetrics.registerFont(TTFont("Arial", str(ARIAL_REGULAR_PATH)))
            if "Arial-Bold" not in registered:
                pdfmetrics.registerFont(TTFont("Arial-Bold", str(ARIAL_BOLD_PATH)))
            return "Arial", "Arial-Bold"
        except Exception:
            pass
    return "Helvetica", "Helvetica-Bold"


def _format_currency(amount: Decimal | int | float) -> str:
    return f"{int(amount):,}".replace(",", ".") + " VND"


def _truncate_text(text: str, max_chars: int) -> str:
    cleaned = (text or "").strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 3] + "..."


def _draw_invoice_header(
    pdf: canvas.Canvas,
    *,
    width: float,
    top_y: float,
    margin_x: float,
    regular_font: str,
    bold_font: str,
    order: Order,
) -> float:
    """Render store banner and invoice metadata block, returning the next Y cursor."""
    pdf.setFillColor(colors.HexColor("#312E81"))
    pdf.rect(margin_x, top_y - 22 * mm, width - 2 * margin_x, 22 * mm, fill=1, stroke=0)

    pdf.setFillColor(colors.white)
    pdf.setFont(bold_font, 16)
    pdf.drawString(margin_x + 6 * mm, top_y - 9 * mm, "TECHLIVE STORE")
    pdf.setFont(regular_font, 9.5)
    pdf.drawString(
        margin_x + 6 * mm,
        top_y - 14.5 * mm,
        "Electronic Invoice & Warranty Certificate",
    )
    pdf.drawString(
        margin_x + 6 * mm,
        top_y - 19 * mm,
        "01 Vo Van Ngan, Thu Duc, Ho Chi Minh City | Hotline: 1900-2411",
    )

    pdf.setFont(bold_font, 11)
    pdf.drawRightString(width - margin_x - 6 * mm, top_y - 9.5 * mm, order.order_code)
    pdf.setFont(regular_font, 9)
    pdf.drawRightString(
        width - margin_x - 6 * mm,
        top_y - 15 * mm,
        f"Status: {order.status} ({order.order_source})",
    )

    y = top_y - 30 * mm
    pdf.setFillColor(colors.HexColor("#0F172A"))
    pdf.setFont(bold_font, 10.5)
    pdf.drawString(margin_x, y, "Customer & Delivery Details")
    pdf.drawString(width / 2 + 5 * mm, y, "Payment Summary")

    y -= 5.5 * mm
    pdf.setFont(regular_font, 9.5)
    pdf.drawString(
        margin_x, y, f"Recipient: {_truncate_text(order.receiver_name, 38)}"
    )
    gateway = order.payment.gateway if order.payment else "COD"
    method = order.payment.method if order.payment else "COD"
    pdf.drawString(width / 2 + 5 * mm, y, f"Gateway: {gateway} ({method})")

    y -= 5 * mm
    pdf.drawString(margin_x, y, f"Phone: {order.receiver_phone}")
    tx_ref = (
        order.payment.transaction_ref
        if order.payment and order.payment.transaction_ref
        else "N/A"
    )
    pdf.drawString(
        width / 2 + 5 * mm, y, f"Transaction Ref: {_truncate_text(tx_ref, 28)}"
    )

    y -= 5 * mm
    full_addr = f"{order.shipping_address_text}, {order.shipping_province}"
    pdf.drawString(margin_x, y, f"Address: {_truncate_text(full_addr, 48)}")
    paid_dt = (
        order.payment.paid_at
        if order.payment and order.payment.paid_at
        else order.created_at
    )
    paid_str = paid_dt.strftime("%Y-%m-%d %H:%M UTC") if paid_dt else "N/A"
    pdf.drawString(width / 2 + 5 * mm, y, f"Timestamp: {paid_str}")

    return y - 9 * mm


def generate_invoice_pdf_bytes(db: Session, order: Order, base_url: str) -> bytes:
    """Generate a ReportLab A4 invoice PDF embedding a SHA-256 verification QR code."""
    if order.status not in CONFIRMED_INVOICE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invoice PDF is only available for confirmed orders",
        )

    if not order.invoice_hash:
        paid_at = (
            order.payment.paid_at
            if order.payment and order.payment.paid_at
            else datetime.now(timezone.utc)
        )
        order.invoice_hash = compute_invoice_hash(
            order.order_code,
            order.total_amount,
            paid_at,
            settings.secret_key,
        )
        db.commit()
        db.refresh(order)

    verify_url = (
        f"{base_url.rstrip('/')}/xac-thuc-hoa-don/{order.order_code}"
        f"?hash={order.invoice_hash}"
    )
    qr_image = qrcode.make(verify_url)
    qr_buffer = BytesIO()
    qr_image.save(qr_buffer, format="PNG")
    qr_buffer.seek(0)
    qr_reader = ImageReader(qr_buffer)

    regular_font, bold_font = _register_fonts()
    pdf_buffer = BytesIO()
    pdf = canvas.Canvas(pdf_buffer, pagesize=A4)
    pdf.setTitle(f"TechLive Invoice - {order.order_code}")

    width, height = A4
    margin_x = 18 * mm
    y = _draw_invoice_header(
        pdf,
        width=width,
        top_y=height - 16 * mm,
        margin_x=margin_x,
        regular_font=regular_font,
        bold_font=bold_font,
        order=order,
    )

    # Itemized table header
    col_no_x = margin_x + 2 * mm
    col_name_x = margin_x + 12 * mm
    col_price_x = width - margin_x - 66 * mm
    col_qty_x = width - margin_x - 36 * mm
    col_sub_x = width - margin_x - 2 * mm

    pdf.setFillColor(colors.HexColor("#F1F5F9"))
    pdf.rect(margin_x, y - 6 * mm, width - 2 * margin_x, 7.5 * mm, fill=1, stroke=0)
    pdf.setFillColor(colors.HexColor("#1E293B"))
    pdf.setFont(bold_font, 9)
    pdf.drawString(col_no_x, y - 4 * mm, "#")
    pdf.drawString(col_name_x, y - 4 * mm, "Product Name")
    pdf.drawRightString(col_price_x, y - 4 * mm, "Unit Price")
    pdf.drawRightString(col_qty_x, y - 4 * mm, "Qty")
    pdf.drawRightString(col_sub_x, y - 4 * mm, "Subtotal")

    y -= 11 * mm
    pdf.setFont(regular_font, 9)

    for idx, item in enumerate(order.items, start=1):
        if y < 78 * mm:
            pdf.showPage()
            y = height - 22 * mm
            pdf.setFont(regular_font, 9)

        pdf.setFillColor(colors.HexColor("#0F172A"))
        pdf.drawString(col_no_x, y, str(idx))
        pdf.drawString(col_name_x, y, _truncate_text(item.product_name_snapshot, 44))
        pdf.drawRightString(col_price_x, y, _format_currency(item.unit_price))
        pdf.drawRightString(col_qty_x, y, str(item.quantity))
        pdf.drawRightString(col_sub_x, y, _format_currency(item.subtotal))

        pdf.setStrokeColor(colors.HexColor("#E2E8F0"))
        pdf.setLineWidth(0.5)
        pdf.line(margin_x, y - 2.5 * mm, width - margin_x, y - 2.5 * mm)
        y -= 7 * mm

    # Totals summary section
    y -= 4 * mm
    if y < 70 * mm:
        pdf.showPage()
        y = height - 24 * mm

    label_x = width - margin_x - 68 * mm
    value_x = width - margin_x - 2 * mm
    summary_rows = [
        ("Subtotal:", _format_currency(order.subtotal_amount)),
        ("Discount:", f"-{_format_currency(order.discount_amount)}"),
        ("Shipping Fee:", _format_currency(order.shipping_fee)),
    ]
    pdf.setFont(regular_font, 9.5)
    pdf.setFillColor(colors.HexColor("#334155"))
    for label, val in summary_rows:
        pdf.drawString(label_x, y, label)
        pdf.drawRightString(value_x, y, val)
        y -= 5.5 * mm

    pdf.setFillColor(colors.HexColor("#312E81"))
    pdf.setFont(bold_font, 11.5)
    pdf.drawString(label_x, y - 1 * mm, "Total Paid:")
    pdf.drawRightString(value_x, y - 1 * mm, _format_currency(order.total_amount))

    # Verification certificate box with QR code at the bottom
    box_bottom = 20 * mm
    box_height = 38 * mm
    pdf.setStrokeColor(colors.HexColor("#CBD5E1"))
    pdf.setFillColor(colors.HexColor("#F8FAFC"))
    pdf.roundRect(
        margin_x,
        box_bottom,
        width - 2 * margin_x,
        box_height,
        3 * mm,
        fill=1,
        stroke=1,
    )

    qr_size = 30 * mm
    qr_x = width - margin_x - qr_size - 4 * mm
    qr_y = box_bottom + 4 * mm
    pdf.drawImage(qr_reader, qr_x, qr_y, width=qr_size, height=qr_size)

    text_x = margin_x + 5 * mm
    text_y = box_bottom + box_height - 8 * mm
    pdf.setFillColor(colors.HexColor("#0F172A"))
    pdf.setFont(bold_font, 10)
    pdf.drawString(text_x, text_y, "Digital Authenticity Verification (SHA-256)")

    pdf.setFont(regular_font, 8.2)
    pdf.setFillColor(colors.HexColor("#475569"))
    pdf.drawString(
        text_x,
        text_y - 6 * mm,
        f"Invoice Hash: {order.invoice_hash}",
    )
    pdf.drawString(
        text_x,
        text_y - 12 * mm,
        f"Verify URL: {_truncate_text(verify_url, 72)}",
    )
    pdf.drawString(
        text_x,
        text_y - 18 * mm,
        "Scan the QR code to verify order integrity directly from TechLive Store.",
    )

    pdf.showPage()
    pdf.save()
    return pdf_buffer.getvalue()


def verify_invoice_certificate(
    db: Session,
    order_code: str,
    provided_hash: str,
) -> dict[str, Any]:
    """Verify an invoice SHA-256 hash against the stored order certificate."""
    order = order_repo.get_order_by_code(db, order_code.strip())
    normalized_hash = (provided_hash or "").strip()

    if order is None:
        return {
            "found": False,
            "valid": False,
            "order": None,
            "provided_hash": normalized_hash,
            "expected_hash_prefix": None,
        }

    expected_prefix = order.invoice_hash[:12] if order.invoice_hash else None
    is_valid = bool(order.invoice_hash) and hmac.compare_digest(
        order.invoice_hash, normalized_hash
    )
    return {
        "found": True,
        "valid": is_valid,
        "order": order,
        "provided_hash": normalized_hash,
        "expected_hash_prefix": expected_prefix,
    }


def generate_authorized_invoice_pdf(
    db: Session,
    current_user: Any,
    order_code: str,
    base_url: str,
) -> bytes:
    """Verify order existence & ownership/RBAC before rendering the invoice PDF."""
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
    return generate_invoice_pdf_bytes(db, order, base_url)
