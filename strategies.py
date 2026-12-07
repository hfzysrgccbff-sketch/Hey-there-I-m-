"""Конструктор стратегий: правила по метрикам ленты сканера, режимы AND / OR / SCORE, версии.
Отсутствующая метрика (None) не считается выполненной и явно попадает в «unknown»."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

METRICS = {
    "liquidity": "Ликвидность, $", "fdv_usd": "FDV, $", "volume_5m": "Объём 5 мин, $", "buys_5m": "Покупки 5 мин",
    "sells_5m": "Продажи 5 мин", "buy_sell_ratio": "Buy/Sell ratio", "age_minutes": "Возраст, мин",
    "gem_score": "Gem Score (только для токенов с анализом)",
}
OPS = {">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, "<": lambda a, b: a < b,
       "==": lambda a, b: a == b}
MODES = ("AND", "OR", "SCORE")
MAX_RULES, MAX_VERSIONS, MAX_STRATEGIES = 12, 20, 30


def validate(raw: dict) -> dict:
    mode = str(raw.get("mode", "AND")).upper()
    if mode not in MODES:
        raise ValueError("Режим: AND, OR или SCORE")
    rules = []
    for r in (raw.get("rules") or [])[:MAX_RULES]:
        metric, op = str(r.get("metric", "")), str(r.get("op", ""))
        if metric not in METRICS:
            raise ValueError(f"Неизвестная метрика: {metric}")
        if op not in OPS:
            raise ValueError(f"Неизвестный оператор: {op}")
        try:
            value, weight = float(r.get("value")), float(r.get("weight", 1))
        except (TypeError, ValueError):
            raise ValueError("Значение и вес должны быть числами")
        if not 0 < weight <= 100:
            raise ValueError("Вес от 0 до 100")
        rules.append({"metric": metric, "op": op, "value": value, "weight": weight})
    if not rules:
        raise ValueError("Добавьте хотя бы одно правило")
    try:
        min_score = float(raw.get("min_score", 60))
    except (TypeError, ValueError):
        raise ValueError("Порог SCORE должен быть числом")
    if not 0 < min_score <= 100:
        raise ValueError("Порог SCORE от 1 до 100")
    return {"mode": mode, "rules": rules, "min_score": min_score}


def evaluate(strategy: dict, row: dict) -> dict:
    passed, failed, unknown = [], [], []
    for r in strategy["rules"]:
        v = row.get(r["metric"])
        if v is None:
            unknown.append(r)
        elif OPS[r["op"]](float(v), r["value"]):
            passed.append(r)
        else:
            failed.append(r)
    total = sum(r["weight"] for r in strategy["rules"])
    score = round(sum(r["weight"] for r in passed) / total * 100, 1)
    mode = strategy["mode"]
    match = (not failed and not unknown) if mode == "AND" else bool(passed) if mode == "OR" else score >= strategy["min_score"]
    return {"match": match, "score": score, "passed": len(passed), "failed": len(failed), "unknown": len(unknown)}


def backtest(strategy: dict, rows: list[dict], limit: int = 20) -> dict:
    """Прогон по токенам ленты. pct известен только для токенов, которые отслеживались ботом; остальные не учитываются."""
    hits = []
    for row in rows:
        e = evaluate(strategy, row)
        if e["match"]:
            hits.append({"mint": row.get("mint"), "name": row.get("name"), "symbol": row.get("symbol"), "score": e["score"],
                         "pct": row.get("pct"), "liquidity": row.get("liquidity")})
    with_pct = [h["pct"] for h in hits if h["pct"] is not None]
    n = len(rows)
    return {"scanned": n, "matched": len(hits), "match_pct": round(len(hits) / n * 100, 1) if n else None,
            "with_outcome": len(with_pct),
            "avg_pct": round(sum(with_pct) / len(with_pct), 2) if with_pct else None,
            "positive_pct": round(sum(1 for p in with_pct if p > 0) / len(with_pct) * 100, 1) if with_pct else None,
            "top": sorted(hits, key=lambda h: -h["score"])[:limit],
            "note": "Прогон по токенам, которые сканер уже видел. Исход (pct) есть только у отслеживавшихся токенов; это не гарантия будущего результата."}


def add_version(store: dict, name: str, strategy: dict) -> dict:
    """store: {name: {"versions": [...]}}. Новая версия добавляется, старые остаются (откат = сохранить старую как новую)."""
    if name not in store and len(store) >= MAX_STRATEGIES:
        raise ValueError(f"Максимум {MAX_STRATEGIES} стратегий")
    entry = store.setdefault(name, {"versions": []})
    entry["versions"].append({"v": (entry["versions"][-1]["v"] + 1) if entry["versions"] else 1,
                              "ts": datetime.now(timezone.utc).isoformat(), **strategy})
    entry["versions"] = entry["versions"][-MAX_VERSIONS:]
    return entry
