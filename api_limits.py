"""Shared async rate limiting and cooldown for upstream APIs."""
from __future__ import annotations

import asyncio
import time
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone


def retry_after_seconds(value: str | None, default: float) -> float:
    """Parse Retry-After as seconds or HTTP date; fall back safely."""
    if not value:
        return max(0.0, default)
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        try:
            dt = parsedate_to_datetime(value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return max(0.0, (dt - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return max(0.0, default)


class AsyncRateLimiter:
    """Serializes request reservations and shares server-imposed cooldowns."""

    def __init__(self, min_interval: float = 6.5):
        self.min_interval = max(0.0, float(min_interval))
        self._lock = asyncio.Lock()
        self._next_request = 0.0
        self._cooldown_until = 0.0

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            allowed = max(self._next_request, self._cooldown_until)
            if allowed > now:
                await asyncio.sleep(allowed - now)
                now = time.monotonic()
            self._next_request = max(now, allowed) + self.min_interval

    def cooldown_remaining(self) -> float:
        return max(0.0, self._cooldown_until - time.monotonic())

    def note_ok(self) -> None:
        self.streak = 0

    async def penalize_429(self, retry_after: str | None) -> float:
        """Escalating shared cooldown (15s, 30s, 60s, max 120s); Retry-After counts only if >= 1s."""
        self.streak = getattr(self, "streak", 0) + 1
        backoff = min(120.0, 15.0 * (2 ** (self.streak - 1)))
        hinted = retry_after_seconds(retry_after, 0.0)
        wait = max(backoff, hinted if hinted >= 1 else 0.0)
        await self.penalize(wait)
        return wait

    async def penalize(self, seconds: float) -> None:
        async with self._lock:
            self._cooldown_until = max(self._cooldown_until, time.monotonic() + max(0.0, seconds))
