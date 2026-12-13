"""Async and sync email delivery service with local outbox fallback logging."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.message import EmailMessage
import json
import logging
from pathlib import Path

import aiosmtplib
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import LiveReminder, LiveSession

logger = logging.getLogger(__name__)

DEFAULT_OUTBOX_LOG = Path("docs/email_outbox.log")


def _write_outbox_entry(
    to_email: str,
    subject: str,
    body: str,
    outbox_path: Path,
) -> dict[str, str]:
    """Append a structured JSON line to the local outbox log for offline inspection."""
    resolved_path = Path(outbox_path)
    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "to": to_email,
        "subject": subject,
        "body": body,
        "mode": "local_log",
    }
    with resolved_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"status": "logged", "to": to_email}


async def send_email_async(
    to_email: str,
    subject: str,
    body: str,
    outbox_path: Path = DEFAULT_OUTBOX_LOG,
) -> dict[str, str]:
    """Send an email via configured SMTP or fall back to appending the local outbox log."""
    smtp_user = (settings.smtp_user or "").strip()
    smtp_password = (settings.smtp_password or "").strip()

    if smtp_user and smtp_password:
        message = EmailMessage()
        message["From"] = smtp_user
        message["To"] = to_email
        message["Subject"] = subject
        message.set_content(body)
        try:
            await aiosmtplib.send(
                message,
                hostname=settings.smtp_host,
                port=settings.smtp_port,
                username=smtp_user,
                password=smtp_password,
                start_tls=settings.smtp_port == 587,
                use_tls=settings.smtp_port == 465,
                timeout=10.0,
            )
            return {"status": "sent", "to": to_email}
        except Exception as exc:
            logger.warning(
                "SMTP delivery failed for %s; falling back to local outbox log: %s",
                to_email,
                exc,
            )

    return _write_outbox_entry(to_email, subject, body, outbox_path)


def send_email_sync(
    to_email: str,
    subject: str,
    body: str,
    outbox_path: Path = DEFAULT_OUTBOX_LOG,
) -> dict[str, str]:
    """Dispatch or locally log an email safely from both sync and async call sites."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(
            send_email_async(to_email, subject, body, outbox_path=outbox_path)
        )

    # When called inside an active event loop (e.g., async FastAPI route), offload
    # asyncio.run to a worker thread so nested loop execution never fails.
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                asyncio.run,
                send_email_async(to_email, subject, body, outbox_path=outbox_path),
            )
            return future.result(timeout=15.0)
    except Exception as exc:
        logger.warning(
            "Async email dispatch offload failed for %s; writing outbox log: %s",
            to_email,
            exc,
        )
        return _write_outbox_entry(to_email, subject, body, outbox_path)


def notify_live_reminders(
    db: Session,
    live_session: LiveSession,
    base_url: str,
    outbox_path: Path = DEFAULT_OUTBOX_LOG,
) -> int:
    """Send launch reminders to unnotified subscribers for a live session and mark them sent."""
    reminders = db.scalars(
        select(LiveReminder)
        .where(
            LiveReminder.live_session_id == live_session.id,
            LiveReminder.is_notified.is_(False),
        )
        .order_by(LiveReminder.id.asc())
    ).all()

    if not reminders:
        return 0

    live_url = f"{base_url.rstrip('/')}/live/{live_session.slug}"
    subject = f"[TechLive Store] Livestream Now Live: {live_session.title}"
    body = (
        f"The livestream '{live_session.title}' has started. "
        f"Join the live room now at {live_url}"
    )

    for reminder in reminders:
        send_email_sync(
            reminder.email,
            subject,
            body,
            outbox_path=outbox_path,
        )
        reminder.is_notified = True
        reminder.notified_at = datetime.now(timezone.utc)

    db.commit()
    return len(reminders)
