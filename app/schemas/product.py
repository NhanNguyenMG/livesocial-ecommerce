"""Pydantic v2 schemas for brands, warranties, products, and reviews."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ProductCategory = Literal["SMARTPHONE", "TABLET", "EARPHONE", "CHARGER", "CABLE"]
ProductStatus = Literal["ACTIVE", "HIDDEN", "OUT_OF_STOCK", "DISCONTINUED"]


class BrandOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    logo_url: str | None = None
    description: str | None = None


class WarrantyPolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    duration_months: int
    coverage: str
    exclusions: str | None = None
    contact_info: str | None = None


class ProductImageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    image_url: str
    is_primary: bool
    sort_order: int


class ReviewCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    content: str = Field(min_length=2, max_length=2000)


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    reviewer_id: int
    reviewer_name: str
    product_id: int
    rating: int
    content: str
    created_at: datetime


class ProductSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sku: str
    live_code: str
    name: str
    slug: str
    price: Decimal
    stock_quantity: int
    category: str
    status: str
    brand_id: int
    specifications: dict[str, Any]
    primary_image_url: str | None = None


class ProductDetailOut(ProductSummaryOut):
    description: str | None = None
    meta_title: str | None = None
    meta_description: str | None = None
    brand: BrandOut
    warranty_policy: WarrantyPolicyOut
    images: list[ProductImageOut] = Field(default_factory=list)
    reviews: list[ReviewOut] = Field(default_factory=list)
    review_count: int = 0
    average_rating: float = 0.0


class ProductListOut(BaseModel):
    items: list[ProductSummaryOut]
    total: int
    page: int
    page_size: int


class ProductCreate(BaseModel):
    sku: str = Field(min_length=2, max_length=60)
    live_code: str = Field(min_length=2, max_length=20)
    name: str = Field(min_length=2, max_length=220)
    slug: str = Field(min_length=2, max_length=240)
    description: str | None = None
    price: Decimal = Field(ge=0)
    stock_quantity: int = Field(default=0, ge=0)
    category: ProductCategory
    status: ProductStatus = "ACTIVE"
    brand_id: int
    warranty_policy_id: int
    specifications: dict[str, Any] = Field(default_factory=dict)
    meta_title: str | None = Field(default=None, max_length=160)
    meta_description: str | None = Field(default=None, max_length=320)


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=220)
    description: str | None = None
    price: Decimal | None = Field(default=None, ge=0)
    stock_quantity: int | None = Field(default=None, ge=0)
    status: ProductStatus | None = None
    specifications: dict[str, Any] | None = None
    meta_title: str | None = Field(default=None, max_length=160)
    meta_description: str | None = Field(default=None, max_length=320)
