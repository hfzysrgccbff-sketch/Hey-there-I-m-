"""Parameter Advisor verification: candidate TP/SL variants checked on real candles with a hold-out.

Pure functions. Candidates are single-parameter changes around the user's current settings. A
candidate is CONFIRMED only if it is clearly better on the older part of the sample (paired verdict
B_BETTER, backtest.MIN_SAMPLE signals) AND still better on the newer, untouched hold-out part. This
reduces, but does not remove, overfitting. Settings are never changed here; it is not a forecast.
"""
from __future__ import annotations
from statistics import mean

import backtest

HOLDOUT_FRACTION = 0.4
MIN_HOLDOUT = 10
FACTORS = (0.7, 1.3)


def candidates(cfg: dict) -> list[dict]:
    """[{label, over}] single-parameter variants that keep TP1 < TP2 < TP3 and SL in 1..99."""
    out = []
    for key, name in (("sl_pct", "SL"), ("tp1_pct", "TP1"), ("tp2_pct", "TP2"), ("tp3_pct", "TP3")):
        base = float(cfg.get(key) or 0)
        if base <= 0:
            continue
        for f in FACTORS:
            v = round(base * f, 1)
            trial = {**cfg, key: v}
            if key == "sl_pct" and not 1 <= v <= 99:
                continue
            if not trial["tp1_pct"] < trial["tp2_pct"] < trial["tp3_pct"]:
                continue
            out.append({"label": f"{name} {base:g} → {v:g}%", "over": {key: v}})
    return out


def _run(items: list[tuple[float, float, list]], cfg: dict) -> list[dict | None]:
    return [backtest.simulate(e, cs, {**cfg, "liquidity": liq}) for e, liq, cs in items]


def verify(items: list[tuple[float, float, list]], cfg: dict) -> dict:
    """items: chronological (oldest first) [(entry, liquidity, candles)]."""
    n = len(items)
    base = {"n": n, "min_sample": backtest.MIN_SAMPLE, "results": []}
    split = int(n * (1 - HOLDOUT_FRACTION))
    if split < backtest.MIN_SAMPLE or n - split < MIN_HOLDOUT:
        return {**base, "status": "INSUFFICIENT",
                "note": f"Нужно минимум {backtest.MIN_SAMPLE} сигналов для подбора и {MIN_HOLDOUT} для проверки на новых; есть {n}."}
    train, hold = items[:split], items[split:]
    ta = _run(train, cfg)
    ha = _run(hold, cfg)
    for cand in candidates(cfg):
        cfg_b = {**cfg, **cand["over"]}
        tc = backtest.compare(list(zip(ta, _run(train, cfg_b))))
        hb = _run(hold, cfg_b)
        hp = [(a, b) for a, b in zip(ha, hb) if a and b]
        h_diff = round(mean(b["pnl_pct"] - a["pnl_pct"] for a, b in hp), 2) if hp else None
        if tc.get("verdict") == "B_BETTER" and h_diff is not None and len(hp) >= MIN_HOLDOUT and h_diff > 0:
            status = "CONFIRMED"
        elif tc.get("verdict") == "B_BETTER":
            status = "FAILED_HOLDOUT"
        else:
            status = "NOT_BETTER"
        base["results"].append({**cand, "status": status, "train_diff": tc.get("avg_diff"), "train_n": tc.get("n"),
                                "holdout_diff": h_diff, "holdout_n": len(hp)})
    confirmed = [r for r in base["results"] if r["status"] == "CONFIRMED"]
    return {**base, "status": "CONFIRMED" if confirmed else "NO_CONFIRMED_CHANGE",
            "note": "Проверка на прошлых свечах, не прогноз. Подтверждённый вариант сначала проверь в Paper на новых сигналах; настройки не менялись."}
