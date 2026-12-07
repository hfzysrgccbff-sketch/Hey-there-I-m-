"""Execution quality: quoted vs actual fill of Live swaps. Pure helpers, no trading logic.

slip_pct > 0 means a worse fill than quoted (fewer tokens bought / less SOL received).
Actual amounts come from the confirmed transaction; when they cannot be read they are None
(unknown) and never estimated.
"""
from __future__ import annotations
from typing import Any

LAMPORTS = 1_000_000_000


def _f(v: Any) -> float | None:
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def slip_pct(quoted: float | None, actual: float | None) -> float | None:
    q, a = _f(quoted), _f(actual)
    if q is None or a is None or q <= 0:
        return None
    return round((q - a) / q * 100, 4)


def parse_fill(tx: dict | None, owner: str, mint: str, side: str) -> float | None:
    """buy: tokens (raw) received by owner; sell: SOL received by owner (fee added back). None if unreadable."""
    if not tx or not isinstance(tx, dict):
        return None
    meta = tx.get("meta") or {}
    if meta.get("err"):
        return None
    try:
        if side == "buy":
            def tot(key: str) -> int:
                return sum(int((b.get("uiTokenAmount") or {}).get("amount", 0)) for b in meta.get(key) or []
                           if b.get("owner") == owner and b.get("mint") == mint)
            return float(tot("postTokenBalances") - tot("preTokenBalances"))
        keys = ((tx.get("transaction") or {}).get("message") or {}).get("accountKeys") or []
        names = [k.get("pubkey") if isinstance(k, dict) else k for k in keys]
        i = names.index(owner)
        delta = int(meta["postBalances"][i]) - int(meta["preBalances"][i])
        fee = int(meta.get("fee", 0)) if i == 0 else 0
        return (delta + fee) / LAMPORTS
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def summarize(rows: list[dict]) -> dict:
    known = [r for r in rows if r.get("slip_pct") is not None]
    out: dict[str, Any] = {"total": len(rows), "measured": len(known), "unknown": len(rows) - len(known)}
    if known:
        s = sorted(r["slip_pct"] for r in known)
        out.update(avg_slip=round(sum(s) / len(s), 3), worst_slip=s[-1], best_slip=s[0],
                   median_slip=s[len(s) // 2])
    imp = [r["impact_pct"] for r in rows if r.get("impact_pct") is not None]
    if imp:
        out["avg_impact"] = round(sum(imp) / len(imp), 3)
    return out
