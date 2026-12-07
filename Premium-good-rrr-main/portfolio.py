"""Portfolio: Paper (USD) и Live (SOL) считаются раздельно и никогда не суммируются."""


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def paper_view(stats: dict | None, positions: list[dict]) -> dict | None:
    """positions: элементы state['paper_positions'] (pnl_usd, size, qty, current_price, status)."""
    if not stats:
        return None
    openp = [p for p in positions if p.get("status") == "open"]
    closed = [p for p in positions if p.get("status") == "closed"]
    value = sum(_f(p.get("qty")) * _f(p.get("current_price")) for p in openp)
    invested = sum(_f(p.get("size")) - _f(p.get("proceeds")) for p in openp)
    equity = _f(stats.get("equity"))
    alloc = [{"symbol": p.get("symbol") or p.get("mint", "")[:6], "value_usd": round(_f(p.get("qty")) * _f(p.get("current_price")), 2),
              "pct": round(_f(p.get("qty")) * _f(p.get("current_price")) / equity * 100, 1) if equity else None} for p in openp]
    alloc.sort(key=lambda a: -a["value_usd"])
    top = alloc[0]["pct"] if alloc else 0.0
    risks = []
    if top and top > 30:
        risks.append(f"Одна позиция занимает {top}% капитала")
    if _f(stats.get("dd_now")) >= 10:
        risks.append(f"Текущая просадка {stats['dd_now']}%")
    if equity and value / equity > 0.7:
        risks.append(f"В позициях {value / equity * 100:.0f}% капитала, свободного мало")
    return {"currency": "USD", "total": equity, "free": _f(stats.get("cash")), "invested": round(invested, 2),
            "positions_value": round(value, 2), "unrealized": round(sum(_f(p.get("pnl_usd")) for p in openp), 2),
            "realized": _f(stats.get("realized_usd")), "roi_pct": _f(stats.get("pnl_pct")),
            "open": openp, "closed": closed[:30], "allocation": alloc, "risks": risks,
            "max_dd": _f(stats.get("max_dd"))}


def live_view(live: dict | None) -> dict | None:
    """Live: в SOL. Нереализованный PNL по позициям не считается: котировки Jupiter не пишутся в позицию, поэтому честно None."""
    if not live:
        return None
    pos = live.get("positions") or []
    openp = [p for p in pos if p.get("status") != "closed"]
    return {"currency": "SOL", "configured": bool(live.get("configured")), "address": live.get("address"),
            "total": live.get("balance"), "invested": round(sum(_f(p.get("spent_sol")) for p in openp), 6),
            "unrealized": None, "realized": _f(live.get("realized_sol")), "open": openp,
            "closed": [p for p in pos if p.get("status") == "closed"], "spent_today": live.get("spent_today"),
            "limits": live.get("cfg")}
