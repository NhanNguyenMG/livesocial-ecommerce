"""Technical SEO endpoints serving dynamic robots.txt and XML sitemap."""

from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models import LiveSession, Product

router = APIRouter(tags=["SEO"])


@router.get("/robots.txt", response_class=PlainTextResponse)
def get_robots_txt() -> PlainTextResponse:
    """Return crawler directives and dynamic sitemap reference."""
    base_url = settings.base_url.rstrip("/")
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin/",
        "Disallow: /host/",
        "Disallow: /api/",
        f"Sitemap: {base_url}/sitemap.xml",
    ]
    return PlainTextResponse("\n".join(lines) + "\n")


def _build_url_entry(loc: str) -> str:
    """Serialize a single XML-escaped <url><loc>...</loc></url> entry."""
    escaped_loc = escape(loc, {'"': "&quot;", "'": "&apos;"})
    return f"  <url>\n    <loc>{escaped_loc}</loc>\n  </url>"


@router.get("/sitemap.xml")
def get_sitemap_xml(db: Session = Depends(get_db)) -> Response:
    """Generate dynamic Sitemap XML covering core pages, active products, and live sessions."""
    base_url = settings.base_url.rstrip("/")
    urls: list[str] = [
        f"{base_url}/",
        f"{base_url}/san-pham",
        f"{base_url}/live",
    ]

    product_slugs = db.scalars(
        select(Product.slug)
        .where(Product.status == "ACTIVE")
        .order_by(Product.id.asc())
    ).all()
    for slug in product_slugs:
        urls.append(f"{base_url}/san-pham/{slug}")

    session_slugs = db.scalars(
        select(LiveSession.slug).order_by(LiveSession.id.asc())
    ).all()
    for slug in session_slugs:
        urls.append(f"{base_url}/live/{slug}")

    url_entries = "\n".join(_build_url_entry(loc) for loc in urls)
    xml_body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{url_entries}\n"
        "</urlset>\n"
    )
    return Response(content=xml_body, media_type="application/xml")
