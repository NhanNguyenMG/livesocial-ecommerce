"""Server-Side Rendered storefront, livestream, invoice verification, and admin pages."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_optional_user
from app.models import LiveSession, User
from app.repositories import product_repo, user_repo
from app.services import (
    invoice_pdf_service,
    live_service,
    order_service,
    product_service,
)

router = APIRouter(tags=["Storefront SSR"])
templates = Jinja2Templates(directory="app/templates")


def _format_vnd(value: Decimal | int | float | None) -> str:
    if value is None:
        return "0₫"
    return f"{int(value):,}".replace(",", ".") + "₫"


templates.env.filters["vnd"] = _format_vnd


def _cart_count(db: Session, user: User | None) -> int:
    if user is None:
        return 0
    return order_service.get_cart(db, user).total_quantity


@router.get("/", response_class=HTMLResponse)
def home_page(
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    featured = product_service.list_products(db, page=1, page_size=8)
    upcoming = db.scalar(
        select(LiveSession)
        .where(LiveSession.status.in_(["LIVE", "SCHEDULED"]))
        .order_by(LiveSession.scheduled_at.asc())
        .limit(1)
    )
    return templates.TemplateResponse(
        request=request,
        name="shop/home.html",
        context={
            "current_user": current_user,
            "cart_count": _cart_count(db, current_user),
            "featured_products": featured.items,
            "upcoming_session": upcoming,
            "canonical_url": f"{settings.base_url.rstrip('/')}/",
        },
    )


@router.get("/san-pham", response_class=HTMLResponse)
def product_list_page(
    request: Request,
    q: str | None = None,
    category: str | None = None,
    brand_slug: str | None = None,
    min_price: str | None = None,
    max_price: str | None = None,
    supports_5g: bool | None = None,
    has_anc: bool | None = None,
    is_fast_charge: bool | None = None,
    sort: str = "newest",
    page: int = 1,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    parsed_min = Decimal(min_price) if min_price and min_price.isdigit() else None
    parsed_max = Decimal(max_price) if max_price and max_price.isdigit() else None

    result = product_service.list_products(
        db,
        q=q or None,
        category=category or None,
        brand_slug=brand_slug or None,
        min_price=parsed_min,
        max_price=parsed_max,
        supports_5g=supports_5g,
        has_anc=has_anc,
        is_fast_charge=is_fast_charge,
        sort=sort,
        page=page,
        page_size=24,
    )
    brands = product_repo.list_brands(db)
    return templates.TemplateResponse(
        request=request,
        name="shop/products.html",
        context={
            "current_user": current_user,
            "cart_count": _cart_count(db, current_user),
            "search_query": q or "",
            "products": result.items,
            "total": result.total,
            "brands": brands,
            "canonical_url": f"{settings.base_url.rstrip('/')}/san-pham",
            "filters": {
                "q": q,
                "category": category,
                "brand_slug": brand_slug,
                "min_price": min_price,
                "max_price": max_price,
                "supports_5g": supports_5g,
                "has_anc": has_anc,
                "is_fast_charge": is_fast_charge,
                "sort": sort,
            },
        },
    )


@router.get("/san-pham/{slug}", response_class=HTMLResponse)
def product_detail_page(
    slug: str,
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    product = product_service.get_product_by_slug(db, slug)
    base_url = settings.base_url.rstrip("/")
    canonical_url = f"{base_url}/san-pham/{product.slug}"
    image_abs = (
        f"{base_url}{product.primary_image_url}"
        if product.primary_image_url and product.primary_image_url.startswith("/")
        else product.primary_image_url
    )

    product_schema: dict = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": product.name,
        "sku": product.sku,
        "description": product.description or product.name,
        "brand": {"@type": "Brand", "name": product.brand.name},
        "offers": {
            "@type": "Offer",
            "url": canonical_url,
            "priceCurrency": "VND",
            "price": int(product.price),
            "availability": (
                "https://schema.org/InStock"
                if product.stock_quantity > 0
                else "https://schema.org/OutOfStock"
            ),
        },
    }
    if image_abs:
        product_schema["image"] = [image_abs]
    if product.review_count > 0:
        product_schema["aggregateRating"] = {
            "@type": "AggregateRating",
            "ratingValue": product.average_rating,
            "reviewCount": product.review_count,
        }
        product_schema["review"] = [
            {
                "@type": "Review",
                "author": {"@type": "Person", "name": r.reviewer_name},
                "reviewRating": {
                    "@type": "Rating",
                    "ratingValue": r.rating,
                    "bestRating": 5,
                },
                "reviewBody": r.content,
            }
            for r in product.reviews[:5]
        ]

    breadcrumb_schema = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": 1,
                "name": "Trang chủ",
                "item": f"{base_url}/",
            },
            {
                "@type": "ListItem",
                "position": 2,
                "name": product.category,
                "item": f"{base_url}/san-pham?category={product.category}",
            },
            {
                "@type": "ListItem",
                "position": 3,
                "name": product.name,
                "item": canonical_url,
            },
        ],
    }

    return templates.TemplateResponse(
        request=request,
        name="shop/product_detail.html",
        context={
            "current_user": current_user,
            "cart_count": _cart_count(db, current_user),
            "product": product,
            "canonical_url": canonical_url,
            "og_image": image_abs,
            "product_schema": product_schema,
            "breadcrumb_schema": breadcrumb_schema,
        },
    )


@router.get("/gio-hang", response_class=HTMLResponse)
def cart_page(
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if current_user is None:
        return RedirectResponse(url="/dang-nhap", status_code=303)
    cart = order_service.get_cart(db, current_user)
    return templates.TemplateResponse(
        request=request,
        name="shop/cart.html",
        context={
            "current_user": current_user,
            "cart_count": cart.total_quantity,
            "cart": cart,
        },
    )


@router.get("/thanh-toan", response_class=HTMLResponse)
def checkout_page(
    request: Request,
    order: str | None = None,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if current_user is None:
        return RedirectResponse(url="/dang-nhap", status_code=303)
    if order:
        return RedirectResponse(url=f"/don-hang/{order}", status_code=303)
    cart = order_service.get_cart(db, current_user)
    addresses = user_repo.list_user_addresses(db, current_user.id)
    default_address = addresses[0] if addresses else None
    return templates.TemplateResponse(
        request=request,
        name="shop/checkout.html",
        context={
            "current_user": current_user,
            "cart_count": cart.total_quantity,
            "cart": cart,
            "default_address": default_address,
        },
    )


@router.get("/don-hang/{order_code}", response_class=HTMLResponse)
def order_detail_page(
    order_code: str,
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if current_user is None:
        return RedirectResponse(url="/dang-nhap", status_code=303)
    order = order_service.get_order_by_code(db, current_user, order_code)
    return templates.TemplateResponse(
        request=request,
        name="shop/order_detail.html",
        context={
            "current_user": current_user,
            "cart_count": _cart_count(db, current_user),
            "order": order,
        },
    )


@router.get("/xac-thuc-hoa-don/{order_code}", response_class=HTMLResponse)
def verify_invoice_page(
    order_code: str,
    request: Request,
    hash_value: str = Query(default="", alias="hash"),
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    verification = invoice_pdf_service.verify_invoice_certificate(
        db, order_code, hash_value
    )
    return templates.TemplateResponse(
        request=request,
        name="shop/verify_invoice.html",
        context={
            "current_user": current_user,
            "cart_count": _cart_count(db, current_user),
            "order_code": order_code,
            "verification": verification,
        },
    )


@router.get("/dang-nhap", response_class=HTMLResponse)
def login_page(
    request: Request,
    current_user: User | None = Depends(get_optional_user),
):
    if current_user is not None:
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="shop/login.html",
        context={"current_user": None, "cart_count": 0},
    )


@router.get("/dang-ky", response_class=HTMLResponse)
def register_page(
    request: Request,
    current_user: User | None = Depends(get_optional_user),
):
    if current_user is not None:
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="shop/register.html",
        context={"current_user": None, "cart_count": 0},
    )


@router.get("/live", response_class=HTMLResponse)
def live_schedule_page(
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    sessions = live_service.list_sessions(db)
    return templates.TemplateResponse(
        request=request,
        name="live/schedule.html",
        context={
            "current_user": current_user,
            "cart_count": _cart_count(db, current_user),
            "sessions": sessions,
            "canonical_url": f"{settings.base_url.rstrip('/')}/live",
        },
    )


@router.get("/live/{slug}", response_class=HTMLResponse)
def live_room_page(
    slug: str,
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    session = live_service.get_session_detail_by_slug(db, slug)
    return templates.TemplateResponse(
        request=request,
        name="live/room.html",
        context={
            "current_user": current_user,
            "cart_count": _cart_count(db, current_user),
            "session": session,
            "canonical_url": f"{settings.base_url.rstrip('/')}/live/{session.slug}",
        },
    )


@router.get("/host/live/{session_id}", response_class=HTMLResponse)
def host_live_console_page(
    session_id: int,
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if current_user is None:
        return RedirectResponse(url="/dang-nhap", status_code=303)
    if current_user.role not in ("HOST", "ADMIN"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Host or Admin role required",
        )
    session = live_service.get_session_detail_by_id(db, session_id)
    orders = live_service.list_session_orders(db, session_id)
    return templates.TemplateResponse(
        request=request,
        name="live/host_console.html",
        context={
            "current_user": current_user,
            "cart_count": _cart_count(db, current_user),
            "session": session,
            "orders": orders,
        },
    )


@router.get("/admin/dashboard", response_class=HTMLResponse)
def admin_dashboard_page(
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if current_user is None:
        return RedirectResponse(url="/dang-nhap", status_code=303)
    if current_user.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required",
        )
    return templates.TemplateResponse(
        request=request,
        name="admin/dashboard.html",
        context={
            "current_user": current_user,
            "cart_count": _cart_count(db, current_user),
        },
    )


@router.get("/admin/products", response_class=HTMLResponse)
def admin_products_page(
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if current_user is None:
        return RedirectResponse(url="/dang-nhap", status_code=303)
    if current_user.role not in ("ADMIN", "STAFF"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin or Staff role required",
        )
    products_out = product_service.list_products(
        db, include_hidden=True, page=1, page_size=100
    )
    brands = product_repo.list_brands(db)
    warranty_policies = product_repo.list_warranty_policies(db)
    return templates.TemplateResponse(
        request=request,
        name="admin/products.html",
        context={
            "current_user": current_user,
            "cart_count": _cart_count(db, current_user),
            "products": products_out.items,
            "brands": brands,
            "warranty_policies": warranty_policies,
        },
    )


@router.get("/admin/orders", response_class=HTMLResponse)
def admin_orders_page(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if current_user is None:
        return RedirectResponse(url="/dang-nhap", status_code=303)
    if current_user.role not in ("ADMIN", "STAFF"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin or Staff role required",
        )
    orders = order_service.list_admin_orders(db, status_filter=status_filter, limit=100)
    return templates.TemplateResponse(
        request=request,
        name="admin/orders.html",
        context={
            "current_user": current_user,
            "cart_count": _cart_count(db, current_user),
            "orders": orders,
            "selected_status": status_filter,
        },
    )
