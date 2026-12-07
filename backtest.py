"""Backtester on real OHLC candles. Pure functions, no network.

Replays a signal entry against later candles with the project's TP/SL levels and the Paper cost model
(fee, slippage, size impact). Conservative rules: if one candle touches both the stop and a target the
stop is taken first; targets fill at their level, never better. Not a forecast; costs of real MEV or
failed transactions are not modelled.
"""
from __future__ import annotations
from typing import Any

import paper

MIN_SAMPLE = 30


def _f(v: Any, d: float = 0.0) -> float:
    try:
        x = float(v)
        return x if x == x else d
    except (TypeError, ValueError):
        return d


def simulate(entry: float, candles: list[dict], cfg: dict) -> dict | None:
    """candles: ascending [{ts,o,h,l,c}] AFTER the signal. Returns result dict, or None without usable data."""
    entry = _f(entry)
    candles = [c for c in candles or [] if _f(c.get("h")) > 0 and _f(c.get("l")) > 0]
    if entry <= 0 or not candles:
        return None
    size, liq = _f(cfg.get("size_usd"), 100.0), _f(cfg.get("liquidity"))
    fee, slip = _f(cfg.get("fee_pct"), 0.5), _f(cfg.get("slip_pct"), 1.0)
    buy = paper.buy_fill(entry, size, liq, fee, slip)
    qty0 = qty = buy["qty"]
    tps = [(entry * (1 + _f(cfg.get(k)) / 100), idx) for idx, k in ((1, "tp1_pct"), (2, "tp2_pct"), (3, "tp3_pct")) if _f(cfg.get(k)) > 0]
    shares = {1: _f(cfg.get("tp1_sell_pct"), 50.0) / 100, 2: _f(cfg.get("tp2_sell_pct"), 30.0) / 100, 3: 1.0}
    sl_price = entry * (1 - _f(cfg.get("sl_pct"), 30.0) / 100) if _f(cfg.get("sl_pct")) > 0 else 0.0
    max_hold = int(_f(cfg.get("max_hold_candles"), 288))
    fees = buy["fee"]
    proceeds = 0.0
    done: set[int] = set()
    exit_reason, held = "END_OF_DATA", 0
    peak = entry
    for i, c in enumerate(candles[:max_hold], 1):
        held = i
        o, h, l = _f(c.get("o")), _f(c.get("h")), _f(c.get("l"))
        peak = max(peak, h)
        if sl_price and l <= sl_price:
            px = min(sl_price, o) if o > 0 else sl_price
            s = paper.sell_fill(px, qty, liq, fee, slip)
            proceeds += s["net"]; fees += s["fee"]; qty = 0.0
            exit_reason = "SL"
            break
        for level, idx in tps:
            if idx in done or h < level:
                continue
            done.add(idx)
            q = qty if idx == 3 else min(qty, qty0 * shares[idx])
            s = paper.sell_fill(level, q, liq, fee, slip)
            proceeds += s["net"]; fees += s["fee"]; qty -= q
            if qty <= 1e-18:
                break
        if qty <= 1e-18:
            exit_reason = "TP3" if 3 in done else "TP_ALL"
            qty = 0.0
            break
    else:
        exit_reason = "TIMEOUT" if len(candles) >= max_hold else "END_OF_DATA"
    if qty > 0:
        last = _f(candles[min(len(candles), max_hold) - 1].get("c"))
        s = paper.sell_fill(last, qty, liq, fee, slip)
        proceeds += s["net"]; fees += s["fee"]
    pnl = proceeds - size
    return {"pnl_usd": round(pnl, 4), "pnl_pct": round(pnl / size * 100, 2), "exit": exit_reason, "held": held,
            "tps": sorted(done), "peak_pct": round((peak / entry - 1) * 100, 1), "fees": round(fees, 4)}


def summarize(results: list[dict], skipped: dict[str, int] | None = None) -> dict:
    res = [r for r in results if r]
    n = len(res)
    out: dict[str, Any] = {"n": n, "skipped": dict(skipped or {}), "min_sample": MIN_SAMPLE}
    if not n:
        out["verdict"] = "UNKNOWN"
        return out
    pcts = sorted(r["pnl_pct"] for r in res)
    wins = [r for r in res if r["pnl_usd"] > 0]
    gain = sum(r["pnl_usd"] for r in wins)
    loss = -sum(r["pnl_usd"] for r in res if r["pnl_usd"] < 0)
    cum = peak = dd = 0.0
    for r in res:
        cum += r["pnl_usd"]; peak = max(peak, cum); dd = max(dd, peak - cum)
    exits: dict[str, int] = {}
    for r in res:
        exits[r["exit"]] = exits.get(r["exit"], 0) + 1
    out.update(win_rate=round(len(wins) / n * 100, 1), avg_pct=round(sum(pcts) / n, 2), median_pct=pcts[n // 2],
               total_usd=round(sum(r["pnl_usd"] for r in res), 2), best_pct=pcts[-1], worst_pct=pcts[0],
               profit_factor=round(gain / loss, 2) if loss > 0 else None, max_drawdown_usd=round(dd, 2),
               exits=dict(sorted(exits.items(), key=lambda x: -x[1])),
               verdict="INSUFFICIENT" if n < MIN_SAMPLE else ("POSITIVE" if out_total(res) > 0 else "NEGATIVE"))
    return out


def out_total(res: list[dict]) -> float:
    return sum(r["pnl_usd"] for r in res)


def compare(pairs: list[tuple[dict, dict]], min_sample: int = MIN_SAMPLE) -> dict:
    """Paired A/B on the SAME signals and candles. pairs: [(result_a, result_b)].

    Verdict needs n >= min_sample and a mean per-signal difference of at least two standard errors;
    otherwise NO_CLEAR_DIFFERENCE. B is never declared better on a small or noisy sample."""
    from statistics import mean, stdev
    pairs = [(a, b) for a, b in pairs if a and b]
    n = len(pairs)
    out: dict[str, Any] = {"n": n, "min_sample": min_sample}
    if not n:
        out["verdict"] = "UNKNOWN"
        return out
    da = [a["pnl_pct"] for a, _ in pairs]
    db_ = [b["pnl_pct"] for _, b in pairs]
    diff = [y - x for x, y in zip(da, db_)]
    out.update(avg_a=round(mean(da), 2), avg_b=round(mean(db_), 2), avg_diff=round(mean(diff), 2),
               b_better=sum(d > 0 for d in diff), a_better=sum(d < 0 for d in diff), same=sum(d == 0 for d in diff),
               total_a=round(sum(a["pnl_usd"] for a, _ in pairs), 2), total_b=round(sum(b["pnl_usd"] for _, b in pairs), 2))
    if n < min_sample:
        out["verdict"] = "INSUFFICIENT"
        return out
    se = stdev(diff) / (n ** 0.5) if n > 1 else 0.0
    m = mean(diff)
    if se == 0:
        out["verdict"] = "B_BETTER" if m > 0 else "A_BETTER" if m < 0 else "NO_CLEAR_DIFFERENCE"
    elif m / se >= 2:
        out["verdict"] = "B_BETTER"
    elif m / se <= -2:
        out["verdict"] = "A_BETTER"
    else:
        out["verdict"] = "NO_CLEAR_DIFFERENCE"
    return out
