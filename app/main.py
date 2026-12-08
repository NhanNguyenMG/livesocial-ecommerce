"""FastAPI application entry point for TechLive Store (Project E1)."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.routers import auth, catalog, orders, pages

app = FastAPI(
    title=settings.app_name,
    description="B2C Social Commerce & Automated Livestream Checkout Platform (ECOM430984 - E1)",
    version="0.1.0",
)

app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(orders.router)
app.include_router(pages.router)


@app.get("/health", tags=["System"])
async def health_check() -> dict[str, str]:
    """Return service liveness status for smoke testing and monitoring."""
    return {"status": "ok", "service": settings.app_name}
