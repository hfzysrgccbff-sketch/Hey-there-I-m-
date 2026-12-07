"""OHLCV loader for GeckoTerminal pools with an SQLite cache. Network goes through an injected get_json
(so the shared rate limiter and 429 cooldown apply). Failures return None = unknown, never invented candles."""
from __future__ import annotations
import time
from typing import Any, Awaitable, Callable

import db

GECKO = "https://api.geckoterminal.com/api/v2/networks/solana"
FETCH_TTL = 3600


def parse(payload: Any) -> list[dict]:
    rows = (((payload or {}).get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
    out = []
    for r in rows:
        try:
            ts, o, h, l, c = int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])
            v = float(r[5]) if len(r) > 5 else 0.0
        except (TypeError, ValueError, IndexError):
            continue
        if min(o, h, l, c) > 0 and h >= l:
            out.append({"ts": ts, "o": o, "h": h, "l": l, "c": c, "v": v})
    out.sort(key=lambda x: x["ts"])
    return out


def cached(pool: str, tf: int, since: int) -> list[dict]:
    with db._lock:
        return [dict(r) for r in db.db().execute(
            "SELECT ts,o,h,l,c,v FROM ohlcv_cache WHERE pool=? AND tf=? AND ts>=? ORDER BY ts", (pool, tf, since))]


def _store(pool: str, tf: int, rows: list[dict]) -> None:
    now = int(time.time())
    with db._lock:
        d = db.db()
        d.executemany("INSERT OR REPLACE INTO ohlcv_cache(pool,tf,ts,o,h,l,c,v) VALUES (?,?,?,?,?,?,?,?)",
                      [(pool, tf, r["ts"], r["o"], r["h"], r["l"], r["c"], r["v"]) for r in rows])
        d.execute("INSERT OR REPLACE INTO ohlcv_fetch(pool,tf,fetched_at,min_ts,max_ts) VALUES (?,?,?,?,?)",
                  (pool, tf, now, rows[0]["ts"] if rows else None, rows[-1]["ts"] if rows else None))
        d.execute("DELETE FROM ohlcv_cache WHERE ts < ?", (now - 30 * 86400,))


async def load(get_json: Callable[..., Awaitable[Any]], pool: str, since: int, until: int, tf: int = 5) -> list[dict] | None:
    """Candles with since <= ts <= until. None when data cannot be obtained or does not reach back to `since`."""
    if not pool:
        return None
    with db._lock:
        m = db.db().execute("SELECT fetched_at,min_ts,max_ts FROM ohlcv_fetch WHERE pool=? AND tf=?", (pool, tf)).fetchone()
    fresh = m and (time.time() - m["fetched_at"] < FETCH_TTL or (m["max_ts"] or 0) >= until)
    if not (fresh and m["min_ts"] is not None and m["min_ts"] <= since + tf * 60):
        try:
            payload = await get_json(f"{GECKO}/pools/{pool}/ohlcv/minute",
                                     {"aggregate": tf, "limit": 1000, "before_timestamp": until + tf * 60, "currency": "usd"})
        except Exception:
            return None
        rows = parse(payload)
        if rows:
            _store(pool, tf, rows)
    got = [r for r in cached(pool, tf, since) if r["ts"] <= until]
    with db._lock:
        m = db.db().execute("SELECT min_ts FROM ohlcv_fetch WHERE pool=? AND tf=?", (pool, tf)).fetchone()
    if not got or not m or m["min_ts"] is None or m["min_ts"] > since + tf * 60:
        return None
    return got
