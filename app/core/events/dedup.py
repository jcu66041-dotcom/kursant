"""Idempotency helpers that protect subscribers from duplicate events.

The outbox delivers *at-least-once*; a subscriber must therefore ignore an
event it has already processed. :class:`Deduplicator` tracks processed
``(event_id, consumer)`` pairs. The default implementation is in-memory (fine
for a single process); a Redis-backed implementation is provided for
multi-worker deployments.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Protocol


class Deduplicator(Protocol):
    """Interface for tracking processed events."""

    def already_processed(self, event_id: str, consumer: str) -> bool: ...

    def mark_processed(self, event_id: str, consumer: str, ttl_seconds: int = 86400) -> None: ...


class InMemoryDeduplicator:
    """Bounded in-memory deduplication (default, single-process safe)."""

    def __init__(self, max_items: int = 100_000) -> None:
        self._items: OrderedDict[str, None] = OrderedDict()
        self._max_items = max_items

    def _key(self, event_id: str, consumer: str) -> str:
        return f"{event_id}:{consumer}"

    def already_processed(self, event_id: str, consumer: str) -> bool:
        return self._key(event_id, consumer) in self._items

    def mark_processed(self, event_id: str, consumer: str, ttl_seconds: int = 86400) -> None:
        del ttl_seconds  # unused in memory; bounded by max_items
        key = self._key(event_id, consumer)
        self._items[key] = None
        while len(self._items) > self._max_items:
            self._items.popitem(last=False)


class RedisDeduplicator:
    """Redis-backed deduplication with TTL (``SET key NX EX ttl``).

    Constructed lazily so importing this module never requires a live Redis.
    """

    def __init__(self, redis_url: str, *, prefix: str = "dutynotify:dedup:") -> None:
        import redis.asyncio as aioredis  # local import: optional dependency wiring

        self._prefix = prefix
        self._redis = aioredis.from_url(redis_url, decode_responses=True)

    def _key(self, event_id: str, consumer: str) -> str:
        return f"{self._prefix}{event_id}:{consumer}"

    def already_processed(self, event_id: str, consumer: str) -> bool:
        # Synchronous check is not available; use a blocking helper via task.
        raise NotImplementedError(
            "RedisDeduplicator.already_processed must be awaited; "
            "use async methods in the worker."
        )

    async def aalready_processed(self, event_id: str, consumer: str) -> bool:
        return bool(await self._redis.exists(self._key(event_id, consumer)))

    def mark_processed(self, event_id: str, consumer: str, ttl_seconds: int = 86400) -> None:
        raise NotImplementedError("Use RedisDeduplicator.amark_processed in async code.")

    async def amark_processed(self, event_id: str, consumer: str, ttl_seconds: int = 86400) -> None:
        await self._redis.set(
            self._key(event_id, consumer), "1", nx=True, ex=ttl_seconds
        )

    async def close(self) -> None:
        await self._redis.aclose()
