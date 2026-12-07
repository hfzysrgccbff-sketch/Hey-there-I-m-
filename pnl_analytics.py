"""PNL-аналитика по закрытым Paper-позициям. Только реальные записи; пустая выборка даёт None, а не нули."""
from __future__ import annotations

import csv
import io
from typing import Any


def _f(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _day(ts: str) -> str:
    return str(ts or "")[:10] or "unknown"


def analyze(positions: list[dict]) -> dict:
    """positions: dict-и paper-позиций (status, pnl_usd, pnl_pct, size, fees, reason, closed, opened, mint, symbol)."""
    closed = [p for p in positions if p.get("status") == "closed"]
    opened = [p for p in positions if p.get("status") == "open"]
    n = len(closed)
    out: dict = {"closed": n, "open": len(opened), "fees_usd": round(sum(_f(p.get("fees")) for p in positions), 4)}
    if not n:
        out.update(pnl_usd=None, win_rate=None, avg_roi=None, avg_win=None, avg_loss=None, profit_factor=None,
                   expectancy_usd=None, max_loss_streak=None, best=None, worst=None, by_reason=[], by_day=[], by_token=[],
                   curve=[], note="Нет закрытых paper-позиций: аналитика появится после первых закрытий.")
        return out
    ordered = sorted(closed, key=lambda p: str(p.get("closed") or ""))
    pnls = [_f(p.get("pnl_usd")) for p in ordered]
    rois = [_f(p.get("pnl_pct")) for p in ordered]
    wins = [x for x in pnls if x > 0]
    losses = [x for x in pnls if x < 0]
    gross_win, gross_loss = sum(wins), -sum(losses)
    streak = best_streak = 0
    for x in pnls:
        streak = streak + 1 if x < 0 else 0
        best_streak = max(best_streak, streak)
    cum, curve = 0.0, []
    for p, x in zip(ordered, pnls):
        cum += x
        curve.append({"ts": p.get("closed"), "cum_usd": round(cum, 4)})

    def group(key) -> list[dict]:
        g: dict[str, list[float]] = {}
        for p, x in zip(ordered, pnls):
            g.setdefault(key(p), []).append(x)
        return [{"key": k, "count": len(v), "pnl_usd": round(sum(v), 4), "win_rate": round(sum(1 for x in v if x > 0) / len(v) * 100, 1)}
                for k, v in g.items()]

    tok = group(lambda p: str(p.get("symbol") or p.get("mint") or "?"))
    out.update(
        pnl_usd=round(sum(pnls), 4), win_rate=round(len(wins) / n * 100, 1), avg_roi=round(sum(rois) / n, 2),
        avg_win=round(gross_win / len(wins), 4) if wins else None, avg_loss=round(-gross_loss / len(losses), 4) if losses else None,
        profit_factor=round(gross_win / gross_loss, 2) if gross_loss else None,
        expectancy_usd=round(sum(pnls) / n, 4), max_loss_streak=best_streak,
        best=max(tok, key=lambda x: x["pnl_usd"]), worst=min(tok, key=lambda x: x["pnl_usd"]),
        by_reason=sorted(group(lambda p: str(p.get("reason") or "—")), key=lambda x: -x["count"]),
        by_day=sorted(group(lambda p: _day(p.get("closed"))), key=lambda x: x["key"]),
        by_token=sorted(tok, key=lambda x: x["pnl_usd"], reverse=True)[:20], curve=curve[-200:],
        note="Paper-симуляция: комиссии и проскальзывание модели учтены, реальное исполнение может отличаться.")
    if not gross_loss:
        out["profit_factor_note"] = "убыточных сделок нет: profit factor не определён"
    return out


def to_csv(positions: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["opened", "closed", "symbol", "name", "mint", "status", "reason", "size_usd", "entry", "pnl_usd", "pnl_pct", "fees_usd"])
    for p in positions:
        w.writerow([p.get("opened"), p.get("closed"), p.get("symbol"), p.get("name"), p.get("mint"), p.get("status"),
                    p.get("reason"), p.get("size"), p.get("entry"), round(_f(p.get("pnl_usd")), 4),
                    round(_f(p.get("pnl_pct")), 2), round(_f(p.get("fees")), 4)])
    return buf.getvalue().encode("utf-8")
