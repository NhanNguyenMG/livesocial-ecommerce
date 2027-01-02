"""Technical SEO service: robots.txt, dynamic XML sitemap, and Schema.org JSON-LD."""

from typing import Any
from xml.sax.saxutils import escape

from sqlalchemy.orm import Session

from app.repositories import livestream_repo, product_repo
from app.schemas.product import ProductDetailOut


def build_robots_txt(base_url: str) -> str:
    """Return crawler directives and dynamic sitemap reference."""
    normalized_base = base_url.rstrip("/")
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin/",
        "Disallow: /host/",
        "Disallow: /api/",
        f"Sitemap: {normalized_base}/sitemap.xml",
    ]
    return "\n".join(lines) + "\n"


def _build_url_entry(loc: str) -> str:
    """Serialize a single XML-escaped <url><loc>...</loc></url> entry."""
    escaped_loc = escape(loc, {'"': "&quot;", "'": "&apos;"})
    return f"  <url>\n    <loc>{escaped_loc}</loc>\n  </url>"


def build_sitemap_xml(db: Session, base_url: str) -> str:
    """Generate dynamic Sitemap XML covering core pages, active products, and live sessions."""
    normalized_base = base_url.rstrip("/")
    urls: list[str] = [
        f"{normalized_base}/",
        f"{normalized_base}/san-pham",
        f"{normalized_base}/live",
    ]

    for slug in product_repo.list_active_product_slugs(db):
        urls.append(f"{normalized_base}/san-pham/{slug}")

    for slug in livestream_repo.list_session_slugs(db):
        urls.append(f"{normalized_base}/live/{slug}")

    url_entries = "\n".join(_build_url_entry(loc) for loc in urls)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{url_entries}\n"
        "</urlset>\n"
    )


def build_product_seo_metadata(
    product: ProductDetailOut, base_url: str
) -> dict[str, Any]:
    """Build canonical URL, OG image, Product JSON-LD, and BreadcrumbList JSON-LD."""
    normalized_base = base_url.rstrip("/")
    canonical_url = f"{normalized_base}/san-pham/{product.slug}"
    image_abs = (
        f"{normalized_base}{product.primary_image_url}"
        if product.primary_image_url and product.primary_image_url.startswith("/")
        else product.primary_image_url
    )

    product_schema: dict[str, Any] = {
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

    breadcrumb_schema: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": 1,
                "name": "Trang chủ",
                "item": f"{normalized_base}/",
            },
            {
                "@type": "ListItem",
                "position": 2,
                "name": product.category,
                "item": f"{normalized_base}/san-pham?category={product.category}",
            },
            {
                "@type": "ListItem",
                "position": 3,
                "name": product.name,
                "item": canonical_url,
            },
        ],
    }

    return {
        "canonical_url": canonical_url,
        "og_image": image_abs,
        "product_schema": product_schema,
        "breadcrumb_schema": breadcrumb_schema,
    }
