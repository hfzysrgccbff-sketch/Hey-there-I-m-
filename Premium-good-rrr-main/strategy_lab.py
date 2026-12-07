"""Strategy Lab: explainable analytics built only from observations already stored by Gem Hunter.

Important limitations are part of the API: tracked-wallet events are not chain-wide buyer data,
co-buy clusters are behavioral correlations (not proof of common ownership), and signal replay
is not an OHLCV backtest. Missing observations remain UNKNOWN.
"""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from statistics import median
from typing import Any


def _num(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
        return out if out == out and abs(out) != float("inf") else default
    except (TypeError, ValueError):
        return default


def wallet_cohorts(events: list[dict], min_shared_mints: int = 2, limit: int = 20) -> dict:
    """Find wallets repeatedly buying the same mints. This is co-activity, not ownership linkage."""
    by_mint: dict[str, set[str]] = defaultdict(set)
    for event in events or []:
        if str(event.get("side", "")).lower() != "buy":
            continue
        wallet, mint = str(event.get("wallet") or ""), str(event.get("mint") or "")
        if wallet and mint:
            by_mint[mint].add(wallet)
    shared: dict[tuple[str, str], set[str]] = defaultdict(set)
    for mint, wallets in by_mint.items():
        # Avoid quadratic explosions on huge holder sets; these are watched-wallet events only.
        for a, b in combinations(sorted(wallets)[:80], 2):
            shared[(a, b)].add(mint)
    edges = [(a, b, mints) for (a, b), mints in shared.items() if len(mints) >= max(2, min_shared_mints)]
    edges.sort(key=lambda row: (-len(row[2]), row[0], row[1]))
    return {
        "status": "CLEAR" if edges else "UNKNOWN",
        "method": "repeated_shared_buys",
        "clusters": [{"wallets": [a, b], "shared_mints": len(mints), "mints": sorted(mints)[:8]}
                     for a, b, mints in edges[:max(1, min(limit, 100))]],
        "wallets_observed": len({w for ws in by_mint.values() for w in ws}),
        "tokens_observed": len(by_mint),
        "note": "Совместные покупки не доказывают общий контроль, финансирование или сговор. В выборке только отслеживаемые кошельки.",
    }


def buyer_metrics(events: list[dict], mint: str | None = None) -> dict:
    rows = [e for e in (events or []) if str(e.get("side", "")).lower() == "buy"
            and (mint is None or str(e.get("mint") or "") == mint)]
    wallets = {str(e.get("wallet")) for e in rows if e.get("wallet")}
    per_wallet: dict[str, int] = defaultdict(int)
    for e in rows:
        if e.get("wallet"):
            per_wallet[str(e["wallet"])] += 1
    total = sum(per_wallet.values())
    top_share = max(per_wallet.values(), default=0) / total * 100 if total else None
    return {"status": "CLEAR" if wallets else "UNKNOWN", "unique_observed_buyers": len(wallets),
            "buy_events": len(rows), "top_wallet_event_share_pct": round(top_share, 1) if top_share is not None else None,
            "scope": "tracked_wallets_only",
            "note": "Это уникальные покупатели среди кошельков, за которыми бот наблюдал; не полный on-chain unique buyers."}


def organic_activity(events: list[dict], mint: str) -> dict:
    rows = [e for e in (events or []) if str(e.get("mint") or "") == mint]
    buys = [e for e in rows if str(e.get("side", "")).lower() == "buy" and e.get("wallet")]
    sells = [e for e in rows if str(e.get("side", "")).lower() == "sell" and e.get("wallet")]
    wallets = {str(e["wallet"]) for e in buys}
    if not buys:
        return {"status": "UNKNOWN", "score": None, "notes": ["Нет наблюдаемых покупок отслеживаемых кошельков"]}
    counts: dict[str, int] = defaultdict(int)
    for e in buys:
        counts[str(e["wallet"])] += 1
    concentration = max(counts.values()) / len(buys) * 100
    breadth = min(100.0, len(wallets) / max(1, len(buys)) * 100)
    sell_pressure = len(sells) / max(1, len(buys) + len(sells)) * 100
    score = max(0.0, min(100.0, breadth * 0.55 + (100 - concentration) * 0.30 + (100 - sell_pressure) * 0.15))
    status = "WARN" if concentration >= 60 or sell_pressure >= 70 else "CLEAR"
    return {"status": status, "score": round(score, 1), "observed_unique_buyers": len(wallets),
            "observed_buys": len(buys), "observed_sells": len(sells),
            "top_wallet_buy_event_share_pct": round(concentration, 1),
            "sell_event_share_pct": round(sell_pressure, 1),
            "notes": ["Оценка только по отслеживаемым кошелькам, не по всем трейдерам пула.",
                      "Это показатель разнообразия наблюдаемых событий, не доказательство органического спроса."]}


def portfolio_risk(positions: list[dict], equity_usd: float | None = None,
                   max_drawdown_pct: float | None = None) -> dict:
    opened = [p for p in (positions or []) if p.get("status") == "open"]
    exposure = sum(max(0.0, _num(p.get("size"))) for p in opened)
    by_mint: dict[str, float] = defaultdict(float)
    for p in opened:
        by_mint[str(p.get("mint") or "unknown")] += max(0.0, _num(p.get("size")))
    equity = _num(equity_usd, 0.0) if equity_usd is not None else 0.0
    concentration = max(by_mint.values(), default=0.0) / exposure * 100 if exposure else 0.0
    exposure_pct = exposure / equity * 100 if equity > 0 else None
    warnings = []
    if exposure_pct is not None and exposure_pct > 80:
        warnings.append("Открытая экспозиция превышает 80% текущего капитала")
    if concentration > 50:
        warnings.append("Более 50% открытой экспозиции сосредоточено в одном токене")
    if max_drawdown_pct is not None and max_drawdown_pct >= 15:
        warnings.append("Историческая просадка Paper достигла 15% или выше")
    return {"status": "WARN" if warnings else ("CLEAR" if opened else "UNKNOWN"),
            "open_positions": len(opened), "exposure_usd": round(exposure, 2),
            "equity_usd": round(equity, 2) if equity_usd is not None else None,
            "exposure_pct_of_equity": round(exposure_pct, 1) if exposure_pct is not None else None,
            "largest_token_share_pct": round(concentration, 1),
            "max_drawdown_pct": round(_num(max_drawdown_pct), 2) if max_drawdown_pct is not None else None,
            "warnings": warnings}


def signal_replay(trades: list[dict], uid: Any, *, tp1: float, tp2: float, tp3: float,
                  sl: float, tp1_share: float = 50, tp2_share: float = 25) -> dict:
    """Replay recorded closed signal outcomes using each signal's saved TP settings when available.

    This is not a candle-level backtest: it cannot reconstruct price paths between recorded checks.
    """
    results = []
    legacy_count = 0
    for trade in trades or []:
        user = (trade.get("u") or {}).get(str(uid), {})
        closed = bool(user.get("closed")) if user else trade.get("status") == "closed"
        if not closed:
            continue
        exit_pct = _num(user.get("exit_pct", trade.get("exit_pct")))
        hits = user.get("hits", trade.get("hits", [])) or []
        hit_text = {str(x).upper() for x in hits}
        hit_nums = {_num(x, float("nan")) for x in hits}
        levels = user.get("tp_pct")
        if not isinstance(levels, (list, tuple)) or len(levels) < 3:
            levels = [tp1, tp2, tp3]
            legacy_count += 1
        level1, level2, level3 = (_num(levels[0]), _num(levels[1]), _num(levels[2]))
        share1 = _num(user.get("tp1_sell_pct"), tp1_share)
        share2 = _num(user.get("tp2_sell_pct"), tp2_share)
        # main.py stores hit levels as numeric percentages. Do not infer hits from peak price.
        f1 = min(1.0, max(0.0, share1 / 100)) if level1 in hit_nums or "TP1" in hit_text else 0.0
        f2 = min(1.0 - f1, max(0.0, share2 / 100)) if level2 in hit_nums or "TP2" in hit_text else 0.0
        f3 = max(0.0, 1.0 - f1 - f2) if level3 in hit_nums or "TP3" in hit_text else 0.0
        remainder = max(0.0, 1.0 - f1 - f2 - f3)
        pnl = f1 * level1 + f2 * level2 + f3 * level3 + remainder * exit_pct
        results.append({"mint": trade.get("mint", ""), "pnl_pct": pnl, "recorded_exit_pct": exit_pct,
                        "recorded_hits": sorted(hit_text), "reason": user.get("closed") or trade.get("reason", ""),
                        "settings_source": "signal_snapshot" if "tp_pct" in user else "legacy_current_settings"})
    if not results:
        return {"status": "UNKNOWN", "sample_size": 0,
                "note": "Нет закрытых сигналов с сохранённым исходом для выбранного пользователя."}
    returns = [r["pnl_pct"] for r in results]
    wins = sum(x > 0 for x in returns)
    return {"status": "ESTIMATE", "sample_size": len(results), "win_rate_pct": round(wins / len(results) * 100, 1),
            "avg_return_pct": round(sum(returns) / len(returns), 2),
            "median_return_pct": round(median(returns), 2), "best_pct": round(max(returns), 2),
            "worst_pct": round(min(returns), 2), "legacy_settings_count": legacy_count,
            "results": results[-100:],
            "parameters": {"fallback_tp1": tp1, "fallback_tp2": tp2, "fallback_tp3": tp3, "fallback_sl": sl,
                           "fallback_tp1_share": tp1_share, "fallback_tp2_share": tp2_share},
            "note": "Реплей закрытых сигналов по записанным TP-hit и exit_pct, с настройками, сохранёнными при создании сигнала (для старых сигналов используется текущий fallback). Не OHLCV-бэктест; порядок касания уровней, комиссии и проскальзывание не пересчитываются."}


def parameter_advice(replay: dict, min_sample: int = 20) -> dict:
    if replay.get("status") != "ESTIMATE" or replay.get("sample_size", 0) < min_sample:
        return {"status": "UNKNOWN", "suggestions": [],
                "note": f"Нужно минимум {min_sample} закрытых сигналов; сейчас {replay.get('sample_size', 0)}."}
    avg = _num(replay.get("avg_return_pct"))
    wr = _num(replay.get("win_rate_pct"))
    suggestions = []
    if wr < 40:
        suggestions.append("Проверь качество входных фильтров и долю ложных сигналов; не увеличивай размер позиции.")
    if avg < 0:
        suggestions.append("Текущая конфигурация имеет отрицательный средний результат в записанной выборке; сравни режимы в Paper до любых изменений.")
    if wr >= 60 and avg > 0:
        suggestions.append("Текущая выборка положительная; проверь результат на более длинном периоде и после комиссий.")
    if not suggestions:
        suggestions.append("Недостаточно оснований менять TP/SL: сначала накопи более крупную выборку и проверь Paper-результат.")
    return {"status": "ADVISORY", "suggestions": suggestions,
            "verify": "Прежде чем менять TP/SL, проверь вариант командой /ab (те же сигналы и свечи) и затем в Paper на новых сигналах; без бэктеста на 30+ сигналах совет не подтверждён.",
            "note": "Совет по историческим результатам, не оптимизация параметров и не торговая рекомендация."}


def missed_runners(calls: list[dict], threshold_pct: float = 100.0) -> dict:
    rows = [c for c in (calls or []) if _num(c.get("peak_pct")) >= threshold_pct]
    rows.sort(key=lambda c: _num(c.get("peak_pct")), reverse=True)
    return {"status": "CLEAR" if calls else "UNKNOWN", "tracked_calls": len(calls or []),
            "runners_over_threshold": len(rows), "threshold_pct": threshold_pct,
            "top": [{"name": x.get("name"), "symbol": x.get("symbol"), "mint": x.get("mint"),
                     "peak_pct": round(_num(x.get("peak_pct")), 1), "current_pct": round(_num(x.get("pct")), 1)}
                    for x in rows[:20]],
            "note": "Считаются только токены, добавленные пользователем в Calls/Watchlist; это не полный список пропущенных сканером монет."}


def rejected_summary(rows: list[dict]) -> dict:
    rows = rows or []
    by_reason: dict[str, int] = defaultdict(int)
    runners = []
    for row in rows:
        by_reason[str(row.get("reason") or "UNKNOWN")] += 1
        base = _num(row.get("reject_price"))
        peak = _num(row.get("peak_price"))
        if base > 0 and peak >= base * 2:
            runners.append({"mint": row.get("mint"), "name": row.get("name"), "symbol": row.get("symbol"),
                            "reason": row.get("reason"), "peak_pct": round((peak / base - 1) * 100, 1),
                            "current_price": row.get("current_price")})
    runners.sort(key=lambda x: x["peak_pct"], reverse=True)
    return {"status": "CLEAR" if rows else "UNKNOWN", "tracked_rejections": len(rows),
            "reason_counts": dict(sorted(by_reason.items(), key=lambda x: (-x[1], x[0]))),
            "by_reason": reason_stats(rows),
            "rejected_runners": len(runners), "top_runners": runners[:20],
            "note": "Рост считается от цены на момент отклонения до максимальной наблюдавшейся цены. Это не симуляция входа/выхода и не полный рынок: наблюдаются только сохранённые отклонённые кандидаты."}


def reason_stats(rows: list[dict], min_sample: int = 10) -> list[dict]:
    """Per filter reason: how rejected tokens later moved. Price-based, not a simulated trade.

    runner = peak >= 2x reject price; dumped = current <= 50% of reject price. Rows without prices
    are counted as unknown. verdict is withheld (INSUFFICIENT) below min_sample priced tokens.
    """
    acc: dict[str, dict] = {}
    for row in rows or []:
        a = acc.setdefault(str(row.get("reason") or "UNKNOWN"),
                           {"total": 0, "priced": 0, "runners": 0, "dumped": 0, "peaks": []})
        a["total"] += 1
        base, peak, cur = _num(row.get("reject_price")), _num(row.get("peak_price")), _num(row.get("current_price"))
        if base <= 0 or peak <= 0:
            continue
        a["priced"] += 1
        a["peaks"].append((peak / base - 1) * 100)
        if peak >= base * 2:
            a["runners"] += 1
        if cur > 0 and cur <= base * 0.5:
            a["dumped"] += 1
    out = []
    for reason, a in acc.items():
        n = a["priced"]
        if n < min_sample:
            verdict = "INSUFFICIENT"
        elif a["runners"] / n >= 0.25 and a["runners"] > a["dumped"]:
            verdict = "COSTLY"       # filter rejects many tokens that later ran
        elif a["dumped"] / n >= 0.5:
            verdict = "PROTECTIVE"   # most rejected tokens later fell by half or more
        else:
            verdict = "MIXED"
        peaks = sorted(a["peaks"])
        out.append({"reason": reason, "total": a["total"], "priced": n, "unknown_price": a["total"] - n,
                    "runners": a["runners"], "dumped": a["dumped"],
                    "runner_rate": round(a["runners"] / n * 100, 1) if n else None,
                    "dump_rate": round(a["dumped"] / n * 100, 1) if n else None,
                    "median_peak_pct": round(peaks[len(peaks) // 2], 1) if peaks else None,
                    "verdict": verdict})
    out.sort(key=lambda x: (-x["total"], x["reason"]))
    return out


def execution_quality(live_positions: list[dict]) -> dict:
    rows = live_positions or []
    closed = [x for x in rows if x.get("status") == "closed" and x.get("pnl_sol") is not None]
    pending = sum(x.get("status") == "pending_confirmation" for x in rows)
    open_count = sum(x.get("status") == "open" for x in rows)
    pnl = sum(_num(x.get("pnl_sol")) for x in closed)
    return {"status": "WARN" if pending else ("CLEAR" if closed else "UNKNOWN"),
            "closed_swaps": len(closed), "open_positions": open_count, "pending_confirmation": pending,
            "realized_pnl_sol": round(pnl, 6),
            "note": "Доступны только итоговые SOL spent/got. Для точного slippage нужен quote price и confirmed fill price для каждого свопа."}


def feature_matrix() -> list[dict]:
    """Honest implementation status for all discussed feature groups."""
    return [
        {"name": "Wallet Clustering", "status": "PARTIAL", "where": "strategy_lab.py + intel.py", "detail": "Кластеры совместных покупок; не доказательство общего владельца."},
        {"name": "Unique Buyers", "status": "PARTIAL", "where": "intel.py / strategy_lab.py", "detail": "Уникальные наблюдаемые кошельки и динамика притока по снимкам (/flow, фоновый снимок открытых Paper-позиций); не все покупатели пула."},
        {"name": "Organic Growth", "status": "PARTIAL", "where": "strategy_lab.py", "detail": "Эвристика по наблюдаемым кошелькам."},
        {"name": "Early Runner Detector", "status": "PARTIAL", "where": "runner.py + /runner", "detail": "Правила: ускорение объёма и покупок, скорость транзакций, ликвидность/FDV, возраст, поток покупателей (RPC), режим. Smart Money: наличие отслеживаемых кошельков среди топ-холдеров (срез, не приток); Dev: история и баланс создателя. Динамика притока и продаж дева во времени в оценке не учтена; не прогноз."},
        {"name": "AI Narrative Hunter", "status": "EXISTS", "where": "llm.py + /ainarr", "detail": "LLM-анализ нарративов; нужен CHEAPDEV_API_KEY."},
        {"name": "Market Regime", "status": "EXISTS", "where": "adv.py: market_state", "detail": "Market Overview по нескольким рыночным сигналам."},
        {"name": "AI Entry Optimizer", "status": "NOT_BUILT", "where": "planned: strategy_lab.py", "detail": "Нужны свечи и проверяемые признаки входа; не подменять AI выдуманным скором."},
        {"name": "Portfolio Risk Manager", "status": "PARTIAL", "where": "risk.py + strategy_lab.py + paper.py", "detail": "Paper-вход проходит гейт: аварийная остановка, лимит позиций, экспозиции и дневного убытка (по умолчанию выключены); также контроль коррелированных позиций, концентрации и риска на сделку (по умолчанию выключены); Live-лимиты живут в trader.py/main.py, не в этом модуле."},
        {"name": "Backtester", "status": "PARTIAL", "where": "strategy_lab.py: signal_replay", "detail": "Реплей исходов сигналов, пока не OHLCV-бэктест."},
        {"name": "Missed Runner Tracker", "status": "PARTIAL", "where": "strategy_lab.py + scan_rejections", "detail": "Пользовательские коллы и сохранённые отклонённые кандидаты; охват зависит от периода наблюдения."},
        {"name": "Rejected Tokens Analytics", "status": "PARTIAL", "where": "migrations/007_strategy_lab.sql + main.py + strategy_lab.py", "detail": "Причины отклонения и дальнейший ценовой пик; не полный OHLCV-реплей."},
        {"name": "A/B Testing", "status": "PARTIAL", "where": "experiments.py + /exp, /ab", "detail": "Сохранённые варианты TP/SL сравниваются на одних и тех же сигналах и свечах; нет параллельного Paper-трекинга новых сигналов и сравнения фильтров."},
        {"name": "Parameter Advisor", "status": "PARTIAL", "where": "strategy_lab.py: parameter_advice + advisor.py", "detail": "Советы по выборке плюс /advise: варианты TP/SL проверяются на свечах с отложенной частью; не автоматическая оптимизация, не оценивает слишком строгие/слабые фильтры."},
        {"name": "Execution Quality Monitor", "status": "PARTIAL", "where": "strategy_lab.py + trader.py", "detail": "PnL/статусы свопов; точный slippage требует логирования quote и fill."},
    ]
