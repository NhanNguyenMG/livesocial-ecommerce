"""TDD unit tests for #MUA regex parser, XSS sanitizer, and comment rate limiter."""

from app.core.websocket_manager import SlidingWindowRateLimiter
from app.services.live_order_parser import (
    parse_live_order_syntax,
    sanitize_comment_text,
)


def test_parse_valid_mua_commands_with_and_without_quantity() -> None:
    cmd1 = parse_live_order_syntax("#MUA DT01 2")
    assert cmd1 is not None
    assert cmd1.error is None
    assert cmd1.live_code == "DT01"
    assert cmd1.quantity == 2

    # Case-insensitive and omitted quantity defaults to 1
    cmd2 = parse_live_order_syntax("  #mua   dt01  ")
    assert cmd2 is not None
    assert cmd2.error is None
    assert cmd2.live_code == "DT01"
    assert cmd2.quantity == 1

    # Max allowed quantity per live order is 5
    cmd3 = parse_live_order_syntax("#MUA TN03 5")
    assert cmd3 is not None
    assert cmd3.error is None
    assert cmd3.live_code == "TN03"
    assert cmd3.quantity == 5


def test_parse_rejects_invalid_quantity_bounds() -> None:
    for raw in ("#MUA DT01 0", "#MUA DT01 6", "#MUA DT01 99"):
        cmd = parse_live_order_syntax(raw)
        assert cmd is not None
        assert cmd.error is not None
        assert cmd.quantity == 0


def test_parse_ignores_regular_chat_messages() -> None:
    assert parse_live_order_syntax("Shop ơi #MUA là sao?") is None
    assert parse_live_order_syntax("Giá sản phẩm này bao nhiêu vậy shop?") is None
    assert parse_live_order_syntax("#MUA") is None


def test_sanitize_comment_strips_html_tags() -> None:
    cleaned = sanitize_comment_text("  <script>alert(1)</script>Hello <b>world</b>  ")
    assert "<script>" not in cleaned
    assert "<b>" not in cleaned
    assert cleaned == "alert(1)Hello world"


def test_sliding_window_rate_limiter_blocks_6th_comment_and_recovers() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=10)
    t0 = 1000.0
    for i in range(5):
        assert limiter.allow("user:1", now=t0 + i) is True

    # 6th request within 10s window is blocked
    assert limiter.allow("user:1", now=t0 + 5.0) is False

    # Different user is unaffected
    assert limiter.allow("user:2", now=t0 + 5.0) is True

    # After 10s from t0, first slot expires and request is allowed again
    assert limiter.allow("user:1", now=t0 + 10.1) is True
