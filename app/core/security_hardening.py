"""CSRF token helpers, shared API rate limiter, and suspicious cancel detection."""

from datetime import datetime, timedelta, timezone
import hmac
import secrets

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.websocket_manager import SlidingWindowRateLimiter
from app.models import Order, SecurityAuditLog

api_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)


def generate_csrf_token() -> str:
    """Generate a cryptographically secure URL-safe CSRF token."""
    return secrets.token_urlsafe(32)


def verify_csrf_token(
    expected_token: str | None, submitted_token: str | None
) -> bool:
    """Validate a submitted CSRF token against the expected token in constant time."""
    if not expected_token or not submitted_token:
        return False
    return hmac.compare_digest(expected_token, submitted_token)


def check_and_log_suspicious_cancel(
    db: Session,
    *,
    user_id: int,
    client_ip: str,
    threshold: int = 3,
) -> bool:
    """Detect >threshold cancelled LIVE orders within 24h and persist a HIGH audit log."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    cancelled_count = int(
        db.scalar(
            select(func.count(Order.id)).where(
                Order.user_id == user_id,
                Order.order_source == "LIVE",
                Order.status == "CANCELLED",
                Order.updated_at >= cutoff,
            )
        )
        or 0
    )
    if cancelled_count > threshold:
        db.add(
            SecurityAuditLog(
                user_id=user_id,
                ip_address=client_ip,
                event_category="SUSPICIOUS_CANCEL",
                severity="HIGH",
                details={"cancelled_live_orders_24h": cancelled_count},
            )
        )
        db.commit()
        return True
    return False
