"""Pydantic v2 schemas for live reminders, event tracking, and referrals."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

TrackingEventType = Literal[
    "page_view",
    "product_view",
    "join_live",
    "comment_order",
    "add_to_cart",
    "begin_checkout",
    "purchase",
    "share_live",
]
DeviceType = Literal["desktop", "mobile", "tablet"]


class LiveReminderCreate(BaseModel):
    """Request payload for subscribing to an upcoming live session reminder."""

    email: EmailStr
    utm_source: str | None = None
    utm_campaign: str | None = None


class LiveReminderOut(BaseModel):
    """Serialized live reminder subscription record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    live_session_id: int
    email: str
    utm_source: str | None
    utm_campaign: str | None
    is_notified: bool
    created_at: datetime


class EventLogCreate(BaseModel):
    """Client-side behavioral tracking event payload."""

    session_id: str = Field(min_length=4, max_length=64)
    event_type: TrackingEventType
    target_id: str | None = None
    utm_source: str | None = None
    utm_medium: str | None = None
    utm_campaign: str | None = None
    device_type: DeviceType = "desktop"


class EventLogOut(BaseModel):
    """Serialized summary of a persisted marketing event log."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    session_id: str
    created_at: datetime


class ReferralStatusOut(BaseModel):
    """Summary of the authenticated user's referral progress and reward status."""

    referral_code: str
    share_url: str
    valid_clicks: int
    invalid_clicks: int
    target_clicks: int
    reward_coupon_code: str | None
