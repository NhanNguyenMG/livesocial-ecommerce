"""Product catalog, search/filter, review, and Admin CRUD REST endpoints."""

from decimal import Decimal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models import User
from app.schemas.product import (
    ProductCreate,
    ProductDetailOut,
    ProductListOut,
    ProductUpdate,
    ReviewCreate,
    ReviewOut,
)
from app.services import product_service

router = APIRouter(prefix="/api/products", tags=["Catalog"])


@router.get("", response_model=ProductListOut)
def list_products(
    q: str | None = None,
    category: str | None = None,
    brand_id: int | None = None,
    brand_slug: str | None = None,
    min_price: Decimal | None = Query(default=None, ge=0),
    max_price: Decimal | None = Query(default=None, ge=0),
    supports_5g: bool | None = None,
    has_anc: bool | None = None,
    is_fast_charge: bool | None = None,
    sort: str = "newest",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=12, ge=1, le=100),
    db: Session = Depends(get_db),
) -> ProductListOut:
    return product_service.list_products(
        db,
        q=q,
        category=category,
        brand_id=brand_id,
        brand_slug=brand_slug,
        min_price=min_price,
        max_price=max_price,
        supports_5g=supports_5g,
        has_anc=has_anc,
        is_fast_charge=is_fast_charge,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.get("/{product_id}", response_model=ProductDetailOut)
def get_product(
    product_id: int, db: Session = Depends(get_db)
) -> ProductDetailOut:
    return product_service.get_product_by_id(db, product_id)


@router.post("", response_model=ProductDetailOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    _: User = Depends(require_roles("ADMIN", "STAFF")),
    db: Session = Depends(get_db),
) -> ProductDetailOut:
    return product_service.create_product(db, payload)


@router.put("/{product_id}", response_model=ProductDetailOut)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    _: User = Depends(require_roles("ADMIN", "STAFF")),
    db: Session = Depends(get_db),
) -> ProductDetailOut:
    return product_service.update_product(db, product_id, payload)


@router.post(
    "/{product_id}/reviews",
    response_model=ReviewOut,
    status_code=status.HTTP_201_CREATED,
)
def post_review(
    product_id: int,
    payload: ReviewCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReviewOut:
    return product_service.add_review(db, current_user, product_id, payload)
