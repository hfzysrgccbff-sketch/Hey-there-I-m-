"""Portfolio Risk Manager for Paper Trading: pure, fail-closed entry gate.

A limit of 0 means "off", so defaults keep existing behaviour. The kill switch and the daily
loss limit always take priority over signals. Evaluates only data we actually hold.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any


def _f(v: Any, d: float = 0.0) -> float:
    try:
        x = float(v)
        return x if x == x and abs(x) != float("inf") else d
    except (TypeError, ValueError):
        return d


def realized_today(positions: list[dict], today: str | None = None) -> float:
    """Sum of pnl_usd of positions closed on the given UTC date (YYYY-MM-DD)."""
    day = today or datetime.now(timezone.utc).date().isoformat()
    return sum(_f(p.get("pnl_usd")) for p in positions or []
               if p.get("status") == "closed" and str(p.get("closed", ""))[:10] == day)


def entry_gate(*, positions: list[dict], equity: float, start_equity: float, mint: str, size_usd: float,
               max_positions: float = 0, max_exposure_pct: float = 0, daily_loss_pct: float = 0,
               max_per_token_usd: float = 0, kill_switch: bool = False, today: str | None = None,
               max_position_pct: float = 0, max_trade_risk_pct: float = 0, stop_loss_pct: float = 0) -> tuple[bool, str]:
    """Return (allowed, reason). Reason is empty when allowed."""
    if kill_switch:
        return False, "аварийная остановка включена"
    opened = [p for p in positions or [] if p.get("status") == "open"]
    if max_positions and len(opened) >= int(max_positions):
        return False, f"лимит открытых позиций {int(max_positions)}"
    if mint and any(p.get("mint") == mint for p in opened):
        return False, "позиция по этому токену уже открыта"
    exposure = sum(max(0.0, _f(p.get("size"))) for p in opened)
    if max_exposure_pct:
        if _f(equity) <= 0:
            return False, "капитал неизвестен, экспозиция не проверена"
        if (exposure + size_usd) / equity * 100 > max_exposure_pct:
            return False, f"общая экспозиция превысит {max_exposure_pct:g}% капитала"
    if max_per_token_usd and size_usd > max_per_token_usd:
        return False, f"размер больше лимита на токен ${max_per_token_usd:g}"
    if max_position_pct:
        if _f(equity) <= 0:
            return False, "капитал неизвестен, концентрация не проверена"
        if size_usd / equity * 100 > max_position_pct:
            return False, f"концентрация: позиция больше {max_position_pct:g}% капитала"
    if max_trade_risk_pct:
        if _f(equity) <= 0 or _f(stop_loss_pct) <= 0:
            return False, "капитал или Stop Loss неизвестны, риск сделки не проверен"
        if size_usd * stop_loss_pct / 100 / equity * 100 > max_trade_risk_pct:
            return False, f"риск сделки (размер x SL) больше {max_trade_risk_pct:g}% капитала"
    if daily_loss_pct:
        base = _f(start_equity) or _f(equity)
        if base <= 0:
            return False, "капитал неизвестен, дневной лимит не проверен"
        loss = -realized_today(positions, today)
        if loss / base * 100 >= daily_loss_pct:
            return False, f"дневной лимит убытка {daily_loss_pct:g}% исчерпан"
    return True, ""


def correlated_open(mint: str, open_mints: list[str], rows: list[dict], min_shared: int = 3,
                    max_mints_per_wallet: int = 40) -> dict[str, int]:
    """Open positions whose recorded buyers overlap with the new token's buyers.

    rows: {mint, wallet, buys} from pool_flow_wallets. Returns {open_mint: shared_wallets} for overlaps
    of at least min_shared. Wallets seen buying very many tokens (routers/bots) are ignored. This is
    behavioural correlation only; without recorded buyers for a token the result is empty (unknown).
    """
    by_wallet: dict[str, set[str]] = {}
    for r in rows or []:
        if _f(r.get("buys")) > 0 and r.get("wallet") and r.get("mint"):
            by_wallet.setdefault(r["wallet"], set()).add(r["mint"])
    wanted = {m for m in open_mints or [] if m and m != mint}
    out: dict[str, int] = {}
    for ms in by_wallet.values():
        if mint in ms and len(ms) <= max_mints_per_wallet:
            for m in ms & wanted:
                out[m] = out.get(m, 0) + 1
    return {m: c for m, c in out.items() if c >= min_shared}


def correlation_gate(max_correlated: float, mint: str, open_mints: list[str], rows: list[dict],
                     min_shared: int = 3) -> tuple[bool, str]:
    """Block entry when too many open positions share buyers with this token. 0 = off."""
    if not max_correlated:
        return True, ""
    hits = correlated_open(mint, open_mints, rows, min_shared)
    if len(hits) >= int(max_correlated):
        return False, f"{len(hits)} открытых позиций с общими покупателями (лимит {int(max_correlated)}); это корреляция, а не доказанная связь"
    return True, ""


def live_daily_loss_gate(positions: list[dict], balance_sol: float | None, limit_pct: float,
                         today: str | None = None) -> tuple[bool, str]:
    """Live daily loss limit in SOL. positions: live records with status/pnl_sol/closed_day.

    Loss = -(sum of pnl_sol closed today), only if negative. Base = wallet balance + that loss
    (approximate start-of-day balance). 0 = off. Unknown balance with a limit set blocks (fail-closed)."""
    if not limit_pct:
        return True, ""
    day = today or datetime.now(timezone.utc).date().isoformat()
    pnl = sum(_f(p.get("pnl_sol")) for p in positions or []
              if p.get("status") == "closed" and p.get("pnl_sol") is not None and p.get("closed_day") == day)
    loss = max(0.0, -pnl)
    if loss <= 0:
        return True, ""
    if balance_sol is None or _f(balance_sol) <= 0:
        return False, "баланс неизвестен, дневной лимит убытка Live не проверен"
    base = _f(balance_sol) + loss
    if loss / base * 100 >= limit_pct:
        return False, f"дневной лимит убытка Live {limit_pct:g}% исчерпан (убыток {loss:.4f} SOL)"
    return True, ""


def live_exposure_gate(live_positions: list[dict], balance_sol: float | None, buy_sol: float,
                       max_exposure_pct: float = 0, max_position_pct: float = 0,
                       max_trade_risk_pct: float = 0, stop_loss_pct: float = 0) -> tuple[bool, str]:
    """Live exposure, concentration and per-trade risk limits, in % of capital. 0 = off.

    Capital = wallet SOL balance + SOL still in open/pending positions (at cost). Open exposure counts
    open and pending_confirmation positions at spent_sol. Unknown capital (or Stop Loss for the risk
    limit) with a limit set blocks the buy (fail-closed)."""
    if not (max_exposure_pct or max_position_pct or max_trade_risk_pct):
        return True, ""
    open_sol = sum(max(0.0, _f(p.get("spent_sol"))) for p in live_positions or []
                   if p.get("status") in ("open", "pending_confirmation"))
    if balance_sol is None or _f(balance_sol) <= 0:
        return False, "баланс кошелька неизвестен, лимиты Live (экспозиция/концентрация/риск) не проверены"
    capital = _f(balance_sol) + open_sol
    if max_exposure_pct and (open_sol + buy_sol) / capital * 100 > max_exposure_pct:
        return False, f"общая экспозиция Live превысит {max_exposure_pct:g}% капитала"
    if max_position_pct and buy_sol / capital * 100 > max_position_pct:
        return False, f"концентрация: покупка Live больше {max_position_pct:g}% капитала"
    if max_trade_risk_pct:
        if _f(stop_loss_pct) <= 0:
            return False, "Stop Loss неизвестен, риск сделки Live не проверен"
        if buy_sol * stop_loss_pct / 100 / capital * 100 > max_trade_risk_pct:
            return False, f"риск сделки Live (размер x SL) больше {max_trade_risk_pct:g}% капитала"
    return True, ""
