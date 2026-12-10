"""Simple asynchronous rate limiter for outbound Telegram API calls.

Telegram enforces a per-bot messages-per-second budget. The limiter spaces
calls evenly using a monotonic clock; it imposes no process-wide state beyond
a single async lock, which is sufficient for one delivery worker.
"""

from __future__ import annotations

import asyncio
import time


class RateLimiter:
    """Limit calls to ``max_per_second`` per second (default: 1)."""

    def __init__(self, max_per_second: float) -> None:
        self._interval = 1.0 / max_per_second if max_per_second > 0 else 0.0
        self._lock = asyncio.Lock()
        self._next_allowed = 0.0

    async def acquire(self) -> None:
        if self._interval <= 0:
            return
        async with self._lock:
            now = time.monotonic()
            wait = self._next_allowed - now
            if wait > 0:
                await asyncio.sleep(wait)
            self._next_allowed = max(now, self._next_allowed) + self._interval
