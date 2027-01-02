"""FastAPI application entry point for TechLive Store (Project E1)."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.routers import (
    auth,
    catalog,
    dashboard,
    livestream,
    marketing,
    orders,
    pages,
    payments,
    seo,
    shipping,
)
from app.services.reservation_sweeper import reservation_sweeper_loop


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Start and cleanly stop periodic background tasks."""
    sweeper_task = asyncio.create_task(reservation_sweeper_loop(interval_seconds=60))
    try:
        yield
    finally:
        sweeper_task.cancel()
        try:
            await sweeper_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title=settings.app_name,
    description="B2C Social Commerce & Automated Livestream Checkout Platform (ECOM430984 - E1)",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next) -> Response:
    """Attach baseline HTTP security headers to all application responses."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(orders.router)
app.include_router(payments.router)
app.include_router(shipping.router)
app.include_router(livestream.router)
app.include_router(marketing.router)
app.include_router(seo.router)
app.include_router(dashboard.router)
app.include_router(pages.router)


@app.get("/health", tags=["System"])
async def health_check() -> dict[str, str]:
    """Return service liveness status for smoke testing and monitoring."""
    return {"status": "ok", "service": settings.app_name}
