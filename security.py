"""Small fail-closed security primitives for the Telegram Mini App."""
from __future__ import annotations
import time
from collections import defaultdict, deque
from threading import Lock


class SlidingWindowLimiter:
    def __init__(self, limit: int = 60, window_seconds: int = 60, max_keys: int = 10000):
        self.limit = max(1, int(limit))
        self.window = max(1, int(window_seconds))
        self.max_keys = max(100, int(max_keys))
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        stamp = time.monotonic() if now is None else float(now)
        with self._lock:
            if len(self._hits) > self.max_keys:
                # Bound memory under hostile, rotating client identifiers.
                for old_key in list(self._hits)[: max(1, self.max_keys // 10)]:
                    self._hits.pop(old_key, None)
            bucket = self._hits[key]
            cutoff = stamp - self.window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit:
                return False
            bucket.append(stamp)
            return True


def security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    # Telegram Web may embed Mini Apps; CSP allowlists Telegram origins instead of DENY.
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Content-Security-Policy", "frame-ancestors https://web.telegram.org https://*.telegram.org; base-uri 'self'; object-src 'none'")
    response.headers.setdefault("Cache-Control", "no-store")
    return response


def verify_telegram_init_data(init_data: str, bot_token: str, is_owner, is_allowed, now: float | None = None):
    """Return (role, uid) for signed, fresh Telegram initData; otherwise ('', '')."""
    import hashlib
    import hmac
    import json
    import re
    from datetime import datetime, timezone
    from urllib.parse import parse_qsl
    try:
        if not isinstance(init_data, str) or not init_data or len(init_data) > 8192 or not bot_token:
            return "", ""
        fields = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True, max_num_fields=32)
        if len({k for k, _ in fields}) != len(fields):
            return "", ""
        pairs = dict(fields)
        received = pairs.pop("hash", "")
        if len(received) != 64 or not re.fullmatch(r"[0-9a-fA-F]{64}", received):
            return "", ""
        check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
        expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, received.lower()):
            return "", ""
        auth_date = int(pairs.get("auth_date", "0"))
        current = datetime.now(timezone.utc).timestamp() if now is None else float(now)
        age = current - auth_date
        if age < -30 or age > 300:
            return "", ""
        user_data = json.loads(pairs.get("user", "{}"))
        uid = user_data.get("id") if isinstance(user_data, dict) else None
        if isinstance(uid, bool) or not isinstance(uid, int) or uid <= 0:
            return "", ""
        role = "owner" if is_owner(uid) else "user" if is_allowed(uid) else ""
        return (role, str(uid)) if role else ("", "")
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return "", ""
