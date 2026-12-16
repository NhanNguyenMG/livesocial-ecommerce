"""Technical SEO endpoints serving dynamic robots.txt and XML sitemap."""

from fastapi import APIRouter, Depends, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.services import seo_service

router = APIRouter(tags=["SEO"])


@router.get("/robots.txt", response_class=PlainTextResponse)
def get_robots_txt() -> PlainTextResponse:
    """Return crawler directives and dynamic sitemap reference."""
    return PlainTextResponse(seo_service.build_robots_txt(settings.base_url))


@router.get("/sitemap.xml")
def get_sitemap_xml(db: Session = Depends(get_db)) -> Response:
    """Generate dynamic Sitemap XML covering core pages, active products, and live sessions."""
    xml_body = seo_service.build_sitemap_xml(db, settings.base_url)
    return Response(content=xml_body, media_type="application/xml")
