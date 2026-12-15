"""Marketing REST APIs for live reminders, event tracking, and referral redirects."""

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, get_optional_user
from app.models import EventLog, LiveReminder, LiveSession, User
from app.schemas.marketing import (
    EventLogCreate,
    EventLogOut,
    LiveReminderCreate,
    LiveReminderOut,
    ReferralStatusOut,
)
from app.services import marketing_service

router = APIRouter(tags=["Marketing"])

ATTRIBUTION_COOKIE_MAX_AGE = 7 * 24 * 60 * 60


def _extract_client_ip(request: Request) -> str:
    """Resolve visitor IP address from proxy header or socket client."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first_ip = forwarded.split(",")[0].strip()
        if first_ip:
            return first_ip[:45]
    if request.client and request.client.host:
        return request.client.host[:45]
    return "127.0.0.1"


@router.post(
    "/api/live/{session_id}/reminders",
    response_model=LiveReminderOut,
    status_code=status.HTTP_201_CREATED,
)
def subscribe_live_reminder(
    session_id: int,
    payload: LiveReminderCreate,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> LiveReminder:
    """Idempotently subscribe an email address to live session start reminders."""
    return marketing_service.register_live_reminder(
        db,
        session_id=session_id,
        payload=payload,
        user=current_user,
    )


@router.post(
    "/api/marketing/events",
    response_model=EventLogOut,
    status_code=status.HTTP_201_CREATED,
)
def track_marketing_event(
    payload: EventLogCreate,
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> EventLog:
    """Record a behavioral funnel event sent from tracker.js."""
    client_ip = _extract_client_ip(request)
    return marketing_service.record_event(
        db,
        payload=payload,
        user=current_user,
        client_ip=client_ip,
    )


@router.get("/api/marketing/referral/me", response_model=ReferralStatusOut)
def get_my_referral_status(
    session_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReferralStatusOut:
    """Return referral click metrics, share URL, and unlocked 100k reward coupon."""
    return marketing_service.get_referral_status(
        db,
        current_user,
        settings.base_url,
        live_session_id=session_id,
    )


@router.get("/r/{referral_code}")
@router.get("/api/marketing/r/{referral_code}")
def referral_redirect(
    referral_code: str,
    request: Request,
    session_id: int | None = None,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Record referral click with anti-fraud checks, set attribution cookies, and redirect."""
    visitor_ip = _extract_client_ip(request)
    user_agent = request.headers.get("user-agent")
    result = marketing_service.process_referral_click(
        db,
        referral_code=referral_code,
        live_session_id=session_id,
        visitor_ip=visitor_ip,
        user_agent=user_agent,
        current_user=current_user,
    )
    referrer: User = result["referrer"]

    target_url = "/live"
    if session_id is not None:
        live_session = db.scalar(
            select(LiveSession).where(LiveSession.id == session_id)
        )
        if live_session is not None:
            target_url = f"/live/{live_session.slug}"

    response = RedirectResponse(url=target_url, status_code=status.HTTP_302_FOUND)
    cookie_values = {
        "referrer_user_id": str(referrer.id),
        "utm_source": "referral",
        "utm_campaign": "live_referral",
    }
    for key, value in cookie_values.items():
        response.set_cookie(
            key=key,
            value=value,
            max_age=ATTRIBUTION_COOKIE_MAX_AGE,
            httponly=False,
            samesite="lax",
            secure=settings.cookie_secure,
            path="/",
        )
    return response
