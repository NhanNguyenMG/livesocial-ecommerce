"""WebSocket room connection manager, CCV tracker, and sliding-window rate limiter."""

from collections import defaultdict, deque
import time
from typing import Any

from fastapi import WebSocket


class SlidingWindowRateLimiter:
    """In-memory sliding-window rate limiter for chat/comment anti-spam."""

    def __init__(self, max_requests: int = 5, window_seconds: int = 10) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, now: float | None = None) -> bool:
        """Return True if key is within rate limit and record the timestamp."""
        current = time.monotonic() if now is None else now
        bucket = self._buckets[key]
        cutoff = current - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(current)
        return True

    def reset(self) -> None:
        """Clear all tracked rate-limit buckets (used in tests)."""
        self._buckets.clear()


class LiveRoomManager:
    """Manage active WebSocket connections and unique viewer CCV per live session."""

    def __init__(self) -> None:
        # Map session_id -> {websocket: viewer_key (None when excluded from CCV, e.g. Host)}
        self._rooms: dict[int, dict[WebSocket, str | None]] = defaultdict(dict)

    async def connect(
        self,
        session_id: int,
        websocket: WebSocket,
        viewer_key: str | None = None,
    ) -> int:
        await websocket.accept()
        self._rooms[session_id][websocket] = viewer_key
        return self.get_ccv(session_id)

    def disconnect(self, session_id: int, websocket: WebSocket) -> int:
        room = self._rooms.get(session_id)
        if room is not None:
            room.pop(websocket, None)
            if not room:
                self._rooms.pop(session_id, None)
        return self.get_ccv(session_id)

    def has_connections(self, session_id: int) -> bool:
        return bool(self._rooms.get(session_id))

    def get_ccv(self, session_id: int) -> int:
        """Count unique connected non-host viewers in the room."""
        room = self._rooms.get(session_id)
        if not room:
            return 0
        return len({key for key in room.values() if key is not None})

    async def send_personal(
        self, websocket: WebSocket, payload: dict[str, Any]
    ) -> None:
        await websocket.send_json(payload)

    async def broadcast(self, session_id: int, payload: dict[str, Any]) -> None:
        room = list(self._rooms.get(session_id, {}).keys())
        stale: list[WebSocket] = []
        for ws in room:
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(session_id, ws)


live_room_manager = LiveRoomManager()
comment_rate_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=10)
