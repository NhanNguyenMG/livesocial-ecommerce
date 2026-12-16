"""Database repository for catalog products, brands, and reviews."""

from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import Brand, Product, ProductReview, WarrantyPolicy


def list_brands(db: Session) -> list[Brand]:
    return list(db.scalars(select(Brand).order_by(Brand.name.asc())).all())


def list_warranty_policies(db: Session) -> list[WarrantyPolicy]:
    return list(
        db.scalars(select(WarrantyPolicy).order_by(WarrantyPolicy.duration_months.asc())).all()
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
) -> tuple[list[Product], int]:
    stmt = select(Product).options(selectinload(Product.images))

    if not include_hidden:
        stmt = stmt.where(Product.status.in_(["ACTIVE", "OUT_OF_STOCK"]))

    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(pattern),
                Product.live_code.ilike(pattern),
                Product.sku.ilike(pattern),
            )
        )

    if category:
        stmt = stmt.where(Product.category == category.upper())

    if brand_id is not None:
        stmt = stmt.where(Product.brand_id == brand_id)

    if brand_slug:
        stmt = stmt.join(Brand).where(Brand.slug == brand_slug.strip().lower())

    if min_price is not None:
        stmt = stmt.where(Product.price >= min_price)

    if max_price is not None:
        stmt = stmt.where(Product.price <= max_price)

    if supports_5g is True:
        stmt = stmt.where(Product.specifications["supports_5g"].as_boolean().is_(True))

    if has_anc is True:
        stmt = stmt.where(Product.specifications["has_anc"].as_boolean().is_(True))

    if is_fast_charge is True:
        stmt = stmt.where(
            Product.specifications["is_fast_charge"].as_boolean().is_(True)
        )

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = db.scalar(count_stmt) or 0

    if sort == "price_asc":
        stmt = stmt.order_by(Product.price.asc(), Product.id.desc())
    elif sort == "price_desc":
        stmt = stmt.order_by(Product.price.desc(), Product.id.desc())
    else:
        stmt = stmt.order_by(Product.created_at.desc(), Product.id.desc())

    offset = (page - 1) * page_size
    items = list(db.scalars(stmt.offset(offset).limit(page_size)).all())
    return items, total


def get_product_detail_by_id(db: Session, product_id: int) -> Product | None:
    stmt = (
        select(Product)
        .options(
            joinedload(Product.brand),
            joinedload(Product.warranty_policy),
            selectinload(Product.images),
            selectinload(Product.reviews).joinedload(ProductReview.reviewer),
        )
        .where(Product.id == product_id)
    )
    return db.scalar(stmt)


def get_product_detail_by_slug(db: Session, slug: str) -> Product | None:
    stmt = (
        select(Product)
        .options(
            joinedload(Product.brand),
            joinedload(Product.warranty_policy),
            selectinload(Product.images),
            selectinload(Product.reviews).joinedload(ProductReview.reviewer),
        )
        .where(Product.slug == slug)
    )
    return db.scalar(stmt)


def create_product(db: Session, data: dict[str, Any]) -> Product:
    product = Product(**data)
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


def update_product(db: Session, product: Product, data: dict[str, Any]) -> Product:
    for key, value in data.items():
        setattr(product, key, value)
    db.commit()
    db.refresh(product)
    return product


def create_review(
    db: Session, *, product_id: int, reviewer_id: int, rating: int, content: str
) -> ProductReview:
    review = ProductReview(
        product_id=product_id,
        reviewer_id=reviewer_id,
        rating=rating,
        content=content.strip(),
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    return review


def list_active_product_slugs(db: Session) -> list[str]:
    stmt = (
        select(Product.slug)
        .where(Product.status == "ACTIVE")
        .order_by(Product.id.asc())
    )
    return list(db.scalars(stmt).all())
