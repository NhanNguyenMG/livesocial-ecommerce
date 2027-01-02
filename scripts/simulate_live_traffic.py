"""Standalone async live traffic simulator for TechLive Store Livestream sessions."""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
import json
import logging
import random
import sys
from urllib.parse import urlparse

import httpx
import websockets
from websockets.exceptions import ConnectionClosed

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("live_traffic_sim")

CUSTOMER_QUESTIONS = [
    "Shop ơi sản phẩm này có bảo hành chính hãng không?",
    "Có hỗ trợ trả góp 0% qua thẻ không ạ?",
    "Đặt trên Live hôm nay có được miễn phí ship toàn quốc không?",
    "Màu titan còn sẵn hàng giao ngay không shop?",
    "Pin dùng thực tế có trâu không vậy host ơi?",
    "Host giơ cận cảnh hộp nguyên seal giúp mình với!",
]

SIMULATED_UTM_SOURCES = ["tiktok", "facebook", "referral", "google_seo"]


@dataclass(frozen=True)
class SimulatorConfig:
    """Validated runtime configuration for the live traffic simulator."""

    base_url: str
    ws_base_url: str
    session_id: int | None
    viewers: int
    duration: int
    password: str
    dry_run: bool


def build_ws_base_url(base_url: str) -> str:
    """Convert an HTTP(S) base URL into its corresponding WS(S) base URL."""
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid --base-url '{base_url}'. Expected http:// or https:// URL.")
    ws_scheme = "wss" if parsed.scheme == "https" else "ws"
    path = parsed.path.rstrip("/")
    return f"{ws_scheme}://{parsed.netloc}{path}"


def parse_args(argv: list[str] | None = None) -> SimulatorConfig:
    """Parse and validate CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Simulate concurrent viewers, Vietnamese chat comments, and #MUA orders in a TechLive session."
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Target FastAPI base URL (default: http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--session-id",
        type=int,
        default=None,
        help="Livestream session ID; auto-selects active LIVE or latest SCHEDULED session if omitted.",
    )
    parser.add_argument(
        "--viewers",
        type=int,
        default=5,
        help="Number of concurrent simulated customer viewers (default: 5)",
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=20,
        help="Simulation duration in seconds (default: 20)",
    )
    parser.add_argument(
        "--password",
        default="Password123!",
        help="Password for seeded customer accounts (default: Password123!)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate configuration, print execution plan, and exit 0 without contacting the server.",
    )

    args = parser.parse_args(argv)
    if args.viewers < 1:
        parser.error("--viewers must be >= 1")
    if args.duration < 1:
        parser.error("--duration must be >= 1")
    if args.session_id is not None and args.session_id < 1:
        parser.error("--session-id must be >= 1")

    clean_base = args.base_url.rstrip("/")
    try:
        ws_base = build_ws_base_url(clean_base)
    except ValueError as exc:
        parser.error(str(exc))

    return SimulatorConfig(
        base_url=clean_base,
        ws_base_url=ws_base,
        session_id=args.session_id,
        viewers=args.viewers,
        duration=args.duration,
        password=args.password,
        dry_run=args.dry_run,
    )


def customer_emails_for_viewers(viewers: int) -> list[str]:
    """Build seeded customer emails cycling customer01..customer10."""
    return [f"customer{((idx % 10) + 1):02d}@techlive.vn" for idx in range(viewers)]


def print_dry_run_plan(config: SimulatorConfig) -> None:
    """Print deterministic dry-run execution plan without network access."""
    emails = customer_emails_for_viewers(config.viewers)
    target_desc = (
        f"explicit session_id={config.session_id}"
        if config.session_id is not None
        else "auto-select active LIVE session or latest SCHEDULED session via GET /api/live"
    )
    plan = {
        "mode": "dry-run",
        "base_url": config.base_url,
        "ws_endpoint": f"{config.ws_base_url}/ws/live/{{session_id}}",
        "session_selection": target_desc,
        "viewers": config.viewers,
        "duration_seconds": config.duration,
        "accounts": emails,
        "steps": [
            "1. Query GET /api/live and GET /api/live/{session_id} for live_codes",
            "2. Authenticate seeded customer accounts via POST /api/auth/login",
            "3. Open concurrent WebSocket clients with access_token and UTM cookies",
            "4. Send periodic Vietnamese chat questions and #MUA <live_code> 1 commands",
            "5. Log received WS events (ccv_update, new_comment, order_draft_created, stock_updated) and close cleanly",
        ],
    }
    print(json.dumps(plan, indent=2, ensure_ascii=False))


async def resolve_session_and_codes(
    client: httpx.AsyncClient, explicit_session_id: int | None
) -> tuple[int, str, list[str]]:
    """Resolve target session ID and extract available live product codes."""
    session_id = explicit_session_id
    if session_id is None:
        resp = await client.get("/api/live")
        resp.raise_for_status()
        sessions = resp.json()
        if not sessions:
            raise RuntimeError("No livestream sessions found from GET /api/live.")

        live_sessions = [s for s in sessions if s.get("status") == "LIVE"]
        scheduled_sessions = sorted(
            [s for s in sessions if s.get("status") == "SCHEDULED"],
            key=lambda s: (s.get("scheduled_at") or "", s.get("id") or 0),
            reverse=True,
        )
        if live_sessions:
            chosen = live_sessions[0]
        elif scheduled_sessions:
            chosen = scheduled_sessions[0]
        else:
            chosen = sessions[0]
        session_id = int(chosen["id"])

    detail_resp = await client.get(f"/api/live/{session_id}")
    detail_resp.raise_for_status()
    detail = detail_resp.json()
    products = detail.get("products") or []
    live_codes = [
        p["live_code"]
        for p in products
        if p.get("live_code")
        and int(p.get("stock_quantity", 0)) > 0
        and int(p.get("remaining_live_quota", 0)) > 0
    ]
    if not live_codes:
        live_codes = [p["live_code"] for p in products if p.get("live_code")]

    return session_id, str(detail.get("status") or "UNKNOWN"), live_codes


async def login_customer(
    client: httpx.AsyncClient, email: str, password: str
) -> str | None:
    """Authenticate a customer and return its access_token JWT cookie value."""
    resp = await client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    if resp.status_code != 200:
        logger.warning("Login failed for %s (HTTP %s)", email, resp.status_code)
        return None
    token = resp.cookies.get("access_token")
    if not token:
        logger.warning("Login succeeded for %s but access_token cookie is missing", email)
    return token


async def _listen_ws_events(viewer_label: str, ws: websockets.ClientConnection, stats: dict[str, int]) -> None:
    """Consume incoming WebSocket broadcasts and unicast events until closed."""
    try:
        async for raw in ws:
            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                continue
            evt_type = event.get("type", "unknown")
            stats["received"] += 1
            if evt_type == "order_draft_created":
                stats["orders_created"] += 1
                logger.info(
                    "[%s] Order created: code=%s amount=%s",
                    viewer_label,
                    event.get("order_code"),
                    event.get("amount"),
                )
            elif evt_type == "order_error":
                logger.warning("[%s] Order error: %s", viewer_label, event.get("message"))
            elif evt_type == "ccv_update":
                logger.info(
                    "[%s] CCV update: ccv=%s minute_revenue=%s",
                    viewer_label,
                    event.get("ccv"),
                    event.get("minute_revenue"),
                )
            elif evt_type in ("stock_updated", "flash_voucher", "session_status"):
                logger.info("[%s] Event %s: %s", viewer_label, evt_type, event)
    except ConnectionClosed:
        return


async def run_viewer_worker(
    viewer_idx: int,
    email: str,
    access_token: str,
    ws_url: str,
    live_codes: list[str],
    duration: int,
) -> dict[str, int]:
    """Connect one simulated viewer over WebSocket, send messages, and close cleanly."""
    viewer_label = f"viewer-{viewer_idx:02d}"
    rng = random.Random(viewer_idx * 97 + len(email))
    utm_source = rng.choice(SIMULATED_UTM_SOURCES)
    cookie_header = (
        f"access_token={access_token}; "
        f"utm_source={utm_source}; "
        f"utm_campaign=live_simulator"
    )
    stats = {"sent": 0, "received": 0, "orders_created": 0}

    loop = asyncio.get_running_loop()
    end_time = loop.time() + duration

    # Stagger initial connection slightly to mirror organic viewer arrivals
    await asyncio.sleep(rng.uniform(0.05, 0.8))

    try:
        async with websockets.connect(
            ws_url,
            additional_headers={"Cookie": cookie_header},
            open_timeout=10,
            close_timeout=5,
        ) as ws:
            logger.info("[%s] Connected (%s, utm=%s)", viewer_label, email, utm_source)
            listener = asyncio.create_task(_listen_ws_events(viewer_label, ws, stats))
            try:
                # Send at most every ~3s to stay comfortably below the 5/10s rate limit
                while loop.time() + 1.0 < end_time:
                    should_order = bool(live_codes) and (
                        stats["sent"] == 1 or rng.random() < 0.35
                    )
                    if should_order:
                        code = rng.choice(live_codes)
                        content = f"#MUA {code} 1"
                    else:
                        content = rng.choice(CUSTOMER_QUESTIONS)

                    await ws.send(json.dumps({"type": "chat_comment", "content": content}))
                    stats["sent"] += 1
                    logger.info("[%s] Sent: %s", viewer_label, content)

                    wait_sec = min(rng.uniform(2.8, 4.5), max(0.2, end_time - loop.time()))
                    await asyncio.sleep(wait_sec)
            finally:
                listener.cancel()
                try:
                    await listener
                except asyncio.CancelledError:
                    pass
    except Exception as exc:
        logger.warning("[%s] WebSocket error: %s", viewer_label, exc)

    logger.info(
        "[%s] Closed cleanly (sent=%d, received=%d, orders=%d)",
        viewer_label,
        stats["sent"],
        stats["received"],
        stats["orders_created"],
    )
    return stats


async def run_simulation(config: SimulatorConfig) -> int:
    """Execute live simulation workflow against the target server."""
    emails = customer_emails_for_viewers(config.viewers)

    async with httpx.AsyncClient(base_url=config.base_url, timeout=10.0) as client:
        try:
            session_id, session_status, live_codes = await resolve_session_and_codes(
                client, config.session_id
            )
        except Exception as exc:
            logger.error("Failed to resolve livestream session from %s: %s", config.base_url, exc)
            return 1

        logger.info(
            "Target session id=%d (status=%s), available live_codes=%s",
            session_id,
            session_status,
            live_codes,
        )

        tokens = await asyncio.gather(
            *(login_customer(client, email, config.password) for email in emails)
        )

    authenticated = [
        (idx + 1, email, token)
        for idx, (email, token) in enumerate(zip(emails, tokens))
        if token
    ]
    if not authenticated:
        logger.error("All customer logins failed. Verify database seeding and server status.")
        return 1

    ws_url = f"{config.ws_base_url}/ws/live/{session_id}"
    logger.info(
        "Starting %d concurrent WebSocket viewers on %s for %ds",
        len(authenticated),
        ws_url,
        config.duration,
    )

    results = await asyncio.gather(
        *(
            run_viewer_worker(idx, email, token, ws_url, live_codes, config.duration)
            for idx, email, token in authenticated
        )
    )

    total_sent = sum(r["sent"] for r in results)
    total_received = sum(r["received"] for r in results)
    total_orders = sum(r["orders_created"] for r in results)
    logger.info(
        "Simulation finished: viewers=%d, messages_sent=%d, events_received=%d, orders_created=%d",
        len(results),
        total_sent,
        total_received,
        total_orders,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    config = parse_args(argv)
    if config.dry_run:
        print_dry_run_plan(config)
        return 0
    return asyncio.run(run_simulation(config))


if __name__ == "__main__":
    sys.exit(main())
