"""Wallet Intelligence: позиции кошелька из записанных smart_events (FIFO). Только наблюдённые данные, без догадок.

Цена события — рыночный снимок около уведомления, а не цена исполнения. Если у какой-то покупки цены нет,
средняя цена входа по токену не считается (None), а не подменяется нулём.
"""
from __future__ import annotations


def _f(x, d=0.0):
    try:
        v = float(x)
        return v if v == v else d
    except (TypeError, ValueError):
        return d


def build(events: list[dict], prices: dict[str, float] | None = None) -> dict:
    """events: по возрастанию времени {mint, side, amount, price|None, ts}. prices: текущие цены по mint (может не быть)."""
    prices = prices or {}
    by: dict[str, dict] = {}
    for e in events:
        mint, side = str(e.get("mint") or ""), str(e.get("side") or "").lower()
        amt, price = _f(e.get("amount")), e.get("price")
        price = _f(price, 0.0) or None
        if not mint or side not in ("buy", "sell") or amt <= 0:
            continue
        p = by.setdefault(mint, {"mint": mint, "buys": 0, "sells": 0, "bought_qty": 0.0, "sold_qty": 0.0, "lots": [],
                                 "realized": 0.0, "realized_known": True, "first_ts": e.get("ts"), "last_ts": e.get("ts"),
                                 "bought_usd": 0.0, "sold_usd": 0.0, "usd_known": True})
        p["last_ts"] = e.get("ts")
        if side == "buy":
            p["buys"] += 1
            p["bought_qty"] += amt
            p["lots"].append([amt, price])
            if price is None:
                p["usd_known"] = False
            else:
                p["bought_usd"] += amt * price
            continue
        p["sells"] += 1
        p["sold_qty"] += amt
        if price is None:
            p["usd_known"] = False
            p["realized_known"] = False
        else:
            p["sold_usd"] += amt * price
        rem = amt
        while rem > 1e-12 and p["lots"]:
            lot = p["lots"][0]
            q = min(rem, lot[0])
            if price is not None and lot[1] is not None:
                p["realized"] += q * (price - lot[1])
            else:
                p["realized_known"] = False
            rem -= q
            lot[0] -= q
            if lot[0] <= 1e-12:
                p["lots"].pop(0)
    positions = []
    tot_real = 0.0
    tot_unreal = 0.0
    unreal_known = False
    for p in by.values():
        open_qty = sum(l[0] for l in p["lots"])
        priced = [l for l in p["lots"] if l[1] is not None]
        avg = None
        if open_qty > 1e-12 and len(priced) == len(p["lots"]):
            avg = sum(l[0] * l[1] for l in priced) / open_qty
        cur = prices.get(p["mint"])
        unreal = None
        if open_qty > 1e-12 and avg is not None and cur:
            unreal = open_qty * (cur - avg)
            tot_unreal += unreal
            unreal_known = True
        if p["realized_known"]:
            tot_real += p["realized"]
        positions.append({
            "mint": p["mint"], "buys": p["buys"], "sells": p["sells"], "bought_qty": p["bought_qty"], "sold_qty": p["sold_qty"],
            "open_qty": open_qty if open_qty > 1e-12 else 0.0, "status": "OPEN" if open_qty > 1e-12 else "CLOSED",
            "avg_entry": avg, "current_price": cur, "unrealized_usd": unreal,
            "unrealized_pct": (cur / avg - 1) * 100 if (avg and cur and open_qty > 1e-12) else None,
            "realized_usd": p["realized"] if p["realized_known"] else None,
            "bought_usd": p["bought_usd"] if p["usd_known"] else None, "sold_usd": p["sold_usd"] if p["usd_known"] else None,
            "first_ts": p["first_ts"], "last_ts": p["last_ts"]})
    positions.sort(key=lambda x: str(x["last_ts"] or ""), reverse=True)
    return {"positions": positions, "open": sum(1 for x in positions if x["status"] == "OPEN"),
            "realized_usd": round(tot_real, 4), "unrealized_usd": round(tot_unreal, 4) if unreal_known else None,
            "note": "FIFO по рыночным снимкам цены около уведомлений, не по ценам исполнения. Комиссии, MEV и проскальзывание не учтены. "
                    "Средняя цена входа и PnL не показываются, если у части сделок цены нет."}
