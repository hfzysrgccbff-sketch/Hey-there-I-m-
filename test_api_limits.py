import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import api_limits


def test_retry_after_seconds():
    assert api_limits.retry_after_seconds("12", 3) == 12
    assert api_limits.retry_after_seconds(None, 3) == 3
    assert api_limits.retry_after_seconds("invalid", 3) == 3


def test_retry_after_http_date():
    target = datetime.now(timezone.utc) + timedelta(seconds=20)
    value = api_limits.retry_after_seconds(format_datetime(target, usegmt=True), 3)
    assert 0 < value <= 20


def test_limiter_serializes_requests():
    async def run():
        limiter = api_limits.AsyncRateLimiter(min_interval=0)
        await asyncio.gather(*(limiter.acquire() for _ in range(10)))
        assert limiter._next_request > 0
    asyncio.run(run())


def test_penalty_sets_shared_cooldown():
    async def run():
        limiter = api_limits.AsyncRateLimiter(min_interval=0)
        await limiter.penalize(15)
        assert limiter._cooldown_until >= asyncio.get_running_loop().time() + 14
    asyncio.run(run())
