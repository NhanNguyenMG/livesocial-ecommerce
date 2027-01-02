"""Business logic for product catalog queries, admin CRUD, and reviews."""

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Product, User
from app.repositories import product_repo
from app.schemas.product import (
    BrandOut,
    ProductCreate,
    ProductDetailOut,
    ProductImageOut,
    ProductListOut,
    ProductSummaryOut,
    ProductUpdate,
    ReviewCreate,
    ReviewOut,
    WarrantyPolicyOut,
)


def _primary_image_url(product: Product) -> str | None:
    if not product.images:
        return None
    for img in product.images:
        if img.is_primary:
            return img.image_url
    return product.images[0].image_url


def _to_summary(product: Product) -> ProductSummaryOut:
    return ProductSummaryOut(
        id=product.id,
        sku=product.sku,
        live_code=product.live_code,
        name=product.name,
        slug=product.slug,
        price=product.price,
        stock_quantity=product.stock_quantity,
        category=product.category,
        status=product.status,
        brand_id=product.brand_id,
        specifications=product.specifications or {},
        primary_image_url=_primary_image_url(product),
    )


def _to_detail(product: Product) -> ProductDetailOut:
    visible_reviews = [r for r in product.reviews if not r.is_hidden]
    visible_reviews.sort(key=lambda r: r.created_at, reverse=True)
    review_count = len(visible_reviews)
    avg_rating = (
        round(sum(r.rating for r in visible_reviews) / review_count, 2)
        if review_count > 0
        else 0.0
    )
    return ProductDetailOut(
        id=product.id,
        sku=product.sku,
        live_code=product.live_code,
        name=product.name,
        slug=product.slug,
        description=product.description,
        price=product.price,
        stock_quantity=product.stock_quantity,
        category=product.category,
        status=product.status,
        brand_id=product.brand_id,
        specifications=product.specifications or {},
        meta_title=product.meta_title,
        meta_description=product.meta_description,
        primary_image_url=_primary_image_url(product),
        brand=BrandOut.model_validate(product.brand),
        warranty_policy=WarrantyPolicyOut.model_validate(product.warranty_policy),
        images=[ProductImageOut.model_validate(img) for img in product.images],
        reviews=[
            ReviewOut(
                id=r.id,
                reviewer_id=r.reviewer_id,
                reviewer_name=r.reviewer.full_name if r.reviewer else "Customer",
                product_id=r.product_id,
                rating=r.rating,
                content=r.content,
                created_at=r.created_at,
            )
            for r in visible_reviews
        ],
        review_count=review_count,
        average_rating=avg_rating,
    )


def list_products(
    db: Session,
    *,
    q: str | None = None,
    category: str | None = None,
    brand_id: int | None = None,
    brand_slug: str | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    supports_5g: bool | None = None,
    has_anc: bool | None = None,
    is_fast_charge: bool | None = None,
    include_hidden: bool = False,
    sort: str = "newest",
    page: int = 1,
    page_size: int = 12,
) -> ProductListOut:
    products, total = product_repo.list_products(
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
        include_hidden=include_hidden,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    return ProductListOut(
        items=[_to_summary(p) for p in products],
        total=total,
        page=page,
        page_size=page_size,
    )


def get_product_by_id(db: Session, product_id: int) -> ProductDetailOut:
    product = product_repo.get_product_detail_by_id(db, product_id)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Product not found"
        )
    return _to_detail(product)


def get_product_by_slug(db: Session, slug: str) -> ProductDetailOut:
    product = product_repo.get_product_detail_by_slug(db, slug)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Product not found"
        )
    return _to_detail(product)


def create_product(db: Session, payload: ProductCreate) -> ProductDetailOut:
    data = payload.model_dump()
    data["live_code"] = data["live_code"].strip().upper()
    data["sku"] = data["sku"].strip().upper()
    try:
        product = product_repo.create_product(db, data)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="SKU, live_code, or slug already exists or invalid foreign key",
        ) from exc
    return get_product_by_id(db, product.id)


def update_product(
    db: Session, product_id: int, payload: ProductUpdate
) -> ProductDetailOut:
    product = product_repo.get_product_detail_by_id(db, product_id)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Product not found"
        )
    changes = payload.model_dump(exclude_unset=True)
    product_repo.update_product(db, product, changes)
    return get_product_by_id(db, product.id)


def add_review(
    db: Session, user: User, product_id: int, payload: ReviewCreate
) -> ReviewOut:
    product = product_repo.get_product_detail_by_id(db, product_id)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Product not found"
        )
    review = product_repo.create_review(
        db,
        product_id=product_id,
        reviewer_id=user.id,
        rating=payload.rating,
        content=payload.content,
    )
    return ReviewOut(
        id=review.id,
        reviewer_id=review.reviewer_id,
        reviewer_name=user.full_name,
        product_id=review.product_id,
        rating=review.rating,
        content=review.content,
        created_at=review.created_at,
    )


def list_brands(db: Session):
    return product_repo.list_brands(db)


def list_warranty_policies(db: Session):
    return product_repo.list_warranty_policies(db)
