import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import security


def _signed_init_data(token: str, user: dict, auth_date: int | None = None) -> str:
    fields = {"auth_date": str(auth_date or int(time.time())), "user": json.dumps(user, separators=(",", ":"))}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_sliding_window_limiter_enforces_limit_and_expires():
    limiter = security.SlidingWindowLimiter(limit=2, window_seconds=10)
    assert limiter.allow("u1", now=100)
    assert limiter.allow("u1", now=101)
    assert not limiter.allow("u1", now=102)
    assert limiter.allow("u1", now=111)


def test_telegram_init_data_valid_and_recent(monkeypatch):
    signed = _signed_init_data("test-bot-token", {"id": 42})
    assert security.verify_telegram_init_data(signed, "test-bot-token", lambda uid: uid == 42, lambda uid: uid == 42) == ("owner", "42")


def test_telegram_init_data_rejects_duplicate_fields(monkeypatch):
    signed = _signed_init_data("test-bot-token", {"id": 42})
    assert security.verify_telegram_init_data(signed + "&auth_date=1", "test-bot-token", lambda uid: True, lambda uid: True) == ("", "")


def test_telegram_init_data_rejects_stale_and_bad_signature(monkeypatch):
    old = _signed_init_data("test-bot-token", {"id": 42}, int(time.time()) - 301)
    assert security.verify_telegram_init_data(old, "test-bot-token", lambda uid: True, lambda uid: True) == ("", "")
    fresh = _signed_init_data("test-bot-token", {"id": 42}) + "x"
    assert security.verify_telegram_init_data(fresh, "test-bot-token", lambda uid: True, lambda uid: True) == ("", "")


def test_security_headers_are_added():
    from aiohttp import web
    response = security.security_headers(web.json_response({"ok": True}))
    assert "web.telegram.org" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"
