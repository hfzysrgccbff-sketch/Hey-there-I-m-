"""Pool flow analytics from observed on-chain transactions (Unique Buyers, Organic Growth, co-buy clusters).

Honest scope: only the most recent transactions of a pool are examined, and the signer of each
transaction is treated as the trader. Buyers that share many tokens are reported as
"co-activity", never as one owner. Too little data yields UNKNOWN, never a clean bill of health.
"""
from __future__ import annotations
import asyncio
from collections import Counter, defaultdict
from typing import Any, Awaitable, Callable

Rpc = Callable[[str, list], Awaitable[Any]]
MIN_EVENTS = 20


def _n(v: Any) -> float:
    try:
        x = float(v)
        return x if x == x else 0.0
    except (TypeError, ValueError):
        return 0.0


def mint_owners(tx: dict | None, mint: str) -> set[str]:
    meta = (tx or {}).get("meta") or {}
    return {b.get("owner") for k in ("preTokenBalances", "postTokenBalances") for b in meta.get(k) or []
            if b.get("mint") == mint and b.get("owner")}


def classify_tx(tx: dict | None, mint: str, pool_owners: frozenset | set = frozenset()) -> dict | None:
    """Return {wallet, side, slot}. Side comes from the fee payer's own balance of `mint`; when the fee payer
    holds none (routers, bots), it is inferred from the pool side: pool lost tokens = a buy happened."""
    if not tx or (tx.get("meta") or {}).get("err"):
        return None
    keys = ((tx.get("transaction") or {}).get("message") or {}).get("accountKeys") or []
    if not keys:
        return None
    signer = keys[0].get("pubkey") if isinstance(keys[0], dict) else keys[0]
    meta = tx.get("meta") or {}

    def bal(key: str) -> float:
        return sum(_n((b.get("uiTokenAmount") or {}).get("uiAmount")) for b in meta.get(key) or []
                   if b.get("owner") == signer and b.get("mint") == mint)
    delta = bal("postTokenBalances") - bal("preTokenBalances")
    inferred = False
    if delta == 0 and pool_owners:
        def pbal(key: str) -> float:
            return sum(_n((b.get("uiTokenAmount") or {}).get("uiAmount")) for b in meta.get(key) or []
                       if b.get("owner") in pool_owners and b.get("mint") == mint)
        pool_delta = pbal("postTokenBalances") - pbal("preTokenBalances")
        delta, inferred = -pool_delta, True
    if not signer or delta == 0:
        return None
    return {"wallet": signer, "side": "buy" if delta > 0 else "sell", "slot": int(tx.get("slot") or 0),
            "inferred": inferred}


def analyze(events: list[dict]) -> dict:
    """Unique buyers/sellers and organic-activity heuristics for one token window."""
    ev = sorted((e for e in events or [] if e.get("wallet")), key=lambda e: e.get("slot", 0))
    buys = [e for e in ev if e["side"] == "buy"]
    sells = [e for e in ev if e["side"] == "sell"]
    buyers, sellers = {e["wallet"] for e in buys}, {e["wallet"] for e in sells}
    base = {"sample_txs": len(ev), "buy_txs": len(buys), "sell_txs": len(sells),
            "unique_buyers": len(buyers), "unique_sellers": len(sellers),
            "scope": "последние транзакции пула; подписант транзакции считается трейдером"}
    if len(ev) < MIN_EVENTS:
        return {**base, "status": "UNKNOWN", "flags": [], "notes": [f"мало данных: {len(ev)} из {MIN_EVENTS} нужных транзакций"]}
    flags: list[str] = []
    per_buyer = Counter(e["wallet"] for e in buys)
    repeat = sum(1 for c in per_buyer.values() if c >= 2)
    top3 = sum(c for _, c in per_buyer.most_common(3)) / len(buys) * 100 if buys else 0.0
    ratio = len(buyers) / len(buys) if buys else 0.0
    half = len(ev) // 2
    first = {e["wallet"] for e in ev[:half] if e["side"] == "buy"}
    second = {e["wallet"] for e in ev[half:] if e["side"] == "buy"}
    new_second = len(second - first)
    slot_counts = Counter(e["slot"] for e in buys)
    burst = max(slot_counts.values(), default=0)
    if buys and ratio < 0.4:
        flags.append(f"мало уникальных покупателей на число покупок ({len(buyers)} из {len(buys)})")
    if buys and top3 >= 50:
        flags.append(f"3 кошелька дают {top3:.0f}% покупок")
    if burst >= 8:
        flags.append(f"{burst} покупок в одном слоте (возможен скоординированный вход или бот)")
    if buys and not sells and len(buys) >= 30:
        flags.append("только покупки без единой продажи в окне (необычно для живого рынка)")
    if second and new_second / len(second) < 0.2:
        flags.append("приток новых покупателей иссяк: во второй половине окна почти все уже покупали")
    status = "RISK" if len(flags) >= 3 else "WARN" if flags else "CLEAR"
    notes = [f"уникальных покупателей {len(buyers)}, продавцов {len(sellers)}; повторных покупателей {repeat}",
             f"новых покупателей во второй половине окна: {new_second} из {len(second)}"]
    if status == "CLEAR":
        notes.append("в проверенном окне флагов нет (не гарантия органичности)")
    return {**base, "status": status, "flags": flags, "notes": notes, "repeat_buyers": repeat,
            "top3_buy_share_pct": round(top3, 1), "buyer_ratio": round(ratio, 2),
            "new_buyers_second_half": new_second}


def inflow_dynamics(snaps: list[dict], min_gap_min: float = 5.0) -> dict:
    """Dynamics of new buyers across snapshots of the same pool taken at different times.

    snaps: [{ts: ISO, buyers: [wallet], sellers: [wallet]}] oldest first. A buyer is "new" in a snapshot
    if no earlier snapshot of ours recorded it. Windows are the most recent transactions only, so on a
    very active pool the counts are a lower bound. Fewer than 3 usable snapshots -> UNKNOWN."""
    from datetime import datetime
    pts = []
    for s in snaps or []:
        try:
            t = datetime.fromisoformat(str(s["ts"]).replace("Z", "+00:00")).timestamp()
        except Exception:
            continue
        pts.append((t, set(s.get("buyers") or []), set(s.get("sellers") or [])))
    pts.sort(key=lambda x: x[0])
    base = {"snapshots": len(pts), "scope": "снимки наших проверок; окно = последние транзакции пула"}
    if len(pts) < 3:
        return {**base, "trend": "UNKNOWN", "intervals": [],
                "note": f"нужно минимум 3 снимка в разное время, сейчас {len(pts)}"}
    seen = set(pts[0][1])
    intervals = []
    for (t0, _, _), (t1, b1, s1) in zip(pts, pts[1:]):
        gap = (t1 - t0) / 60.0
        new = b1 - seen
        returning = b1 & seen
        seen |= b1
        intervals.append({"gap_min": round(gap, 1), "new_buyers": len(new), "returning_buyers": len(returning),
                          "sellers": len(s1), "per_hour": round(len(new) / gap * 60, 1) if gap >= min_gap_min else None})
    usable = [i for i in intervals if i["per_hour"] is not None]
    if len(usable) < 2:
        return {**base, "trend": "UNKNOWN", "intervals": intervals,
                "note": f"интервалы между снимками короче {min_gap_min:g} мин, тренд не оценивается"}
    prev, last = usable[-2]["per_hour"], usable[-1]["per_hour"]
    if prev == 0 and last == 0:
        trend = "STALLED"
    elif prev == 0:
        trend = "ACCELERATING"
    elif last / prev >= 1.5:
        trend = "ACCELERATING"
    elif last / prev <= 0.5:
        trend = "FADING"
    else:
        trend = "STEADY"
    return {**base, "trend": trend, "intervals": intervals, "last_per_hour": last, "prev_per_hour": prev,
            "note": f"новых покупателей в час: {prev:g} -> {last:g}"}


def cohorts(rows: list[dict], min_shared: int = 2, max_mints_per_wallet: int = 40, limit: int = 10) -> dict:
    """Wallets that bought the same tokens repeatedly. rows: {mint, wallet, buys}. Co-activity only."""
    by_wallet: dict[str, set[str]] = defaultdict(set)
    for r in rows or []:
        if _n(r.get("buys")) > 0 and r.get("wallet") and r.get("mint"):
            by_wallet[r["wallet"]].add(r["mint"])
    # Wallets present in very many tokens look like routers/bots and make clusters meaningless.
    by_wallet = {w: m for w, m in by_wallet.items() if len(m) <= max_mints_per_wallet}
    by_mint: dict[str, list[str]] = defaultdict(list)
    for w, ms in by_wallet.items():
        for m in ms:
            by_mint[m].append(w)
    shared: dict[tuple[str, str], int] = defaultdict(int)
    for m, ws in by_mint.items():
        for i, a in enumerate(sorted(ws)[:60]):
            for b in sorted(ws)[:60][i + 1:]:
                shared[(a, b)] += 1
    edges = sorted(((a, b, c) for (a, b), c in shared.items() if c >= max(2, min_shared)), key=lambda x: -x[2])[:limit]
    return {"pairs": [{"a": a, "b": b, "shared_mints": c} for a, b, c in edges],
            "status": "CLEAR" if edges else "UNKNOWN",
            "note": "Совпадение покупок — корреляция поведения, а не доказательство общего владельца."}


async def fetch_events(rpc: Rpc, pool: str, mint: str, limit: int = 40, concurrency: int = 4) -> list[dict]:
    sigs = await rpc("getSignaturesForAddress", [pool, {"limit": max(1, min(limit, 100))}]) or []
    sigs = [s for s in sigs if not s.get("err")]
    sem = asyncio.Semaphore(concurrency)

    async def one(s: dict) -> dict | None:
        async with sem:
            try:
                return await rpc("getTransaction", [s["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 2}])
            except Exception:
                return None
    txs = [t for t in await asyncio.gather(*(one(s) for s in sigs)) if t]
    # Owners present in most transactions are the pool's own accounts (vaults), not traders.
    seen = Counter(o for t in txs for o in mint_owners(t, mint))
    pool_owners = {o for o, c in seen.items() if txs and c / len(txs) >= 0.6}
    return [e for e in (classify_tx(t, mint, pool_owners) for t in txs) if e]
