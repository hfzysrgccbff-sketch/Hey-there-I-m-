"""Solana Gem Hunter Elite: explainable Gem Score v1 (deterministic, not an ML prediction).

Scores use only supplied observations. Missing observations are excluded from the weighted
average and reduce confidence; they are never silently treated as safe or zero-risk.
"""
from __future__ import annotations
import math
from typing import Any

WEIGHTS = {
    "liquidity": 20,
    "volume_activity": 15,
    "holder_base": 15,
    "holder_distribution": 15,
    "developer_history": 15,
    "market_momentum": 10,
    "trade_activity": 10,
}
LABELS = {
    "liquidity": "Ликвидность",
    "volume_activity": "Объём относительно ликвидности",
    "holder_base": "Количество держателей",
    "holder_distribution": "Распределение токенов",
    "developer_history": "История разработчика",
    "market_momentum": "Динамика цены",
    "trade_activity": "Активность торгов",
}


def _num(value: Any) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, value))


def _log_scale(value: float, low: float, high: float) -> float:
    if value <= 0:
        return 0.0
    return _clamp((math.log10(value) - math.log10(low)) / (math.log10(high) - math.log10(low)) * 100)


def gem_score(*, liquidity_usd: Any = None, volume_24h_usd: Any = None,
              holders: Any = None, top10_pct: Any = None, top1_pct: Any = None,
              dev_launches: Any = None, dev_known: bool = False,
              price_change_1h_pct: Any = None, price_change_24h_pct: Any = None,
              buys: Any = None, sells: Any = None, anti_rug_status: str = "UNKNOWN",
              rugged: bool = False, risk_flags: list[str] | None = None) -> dict:
    """Return transparent 0-100 score with coverage and factor-by-factor explanations."""
    factors: dict[str, float | None] = {k: None for k in WEIGHTS}
    reasons: dict[str, list[str]] = {k: [] for k in WEIGHTS}

    liq, vol = _num(liquidity_usd), _num(volume_24h_usd)
    if liq is not None and liq >= 0:
        factors["liquidity"] = _log_scale(liq, 1_000, 1_000_000)
        reasons["liquidity"].append(f"Ликвидность ${liq:,.0f}; выше ликвидность — выше оценка")
    if liq is not None and vol is not None and liq > 0 and vol >= 0:
        turnover = vol / liq
        factors["volume_activity"] = _clamp(turnover / 2 * 100)
        reasons["volume_activity"].append(f"Оборот/ликвидность за 24 ч: {turnover:.2f}x; экстремальный оборот сам по себе не считается гарантией качества")
    h = _num(holders)
    if h is not None and h >= 0:
        factors["holder_base"] = _log_scale(h, 10, 10_000)
        reasons["holder_base"].append(f"Держателей: {int(h):,}")
    t10, t1 = _num(top10_pct), _num(top1_pct)
    if t10 is not None:
        factors["holder_distribution"] = _clamp(100 - max(0, t10 - 10) * 1.5)
        reasons["holder_distribution"].append(f"Топ-10 держателей: {t10:.1f}%")
        if t1 is not None:
            reasons["holder_distribution"].append(f"Крупнейший держатель: {t1:.1f}%")
    launches = _num(dev_launches)
    if dev_known and launches is not None and launches >= 0:
        # Historical launch count is context, not a profitability proxy.
        factors["developer_history"] = _clamp(100 - launches * 12)
        reasons["developer_history"].append(f"Известных запусков разработчика: {int(launches)}; число запусков не раскрывает их исходы")
    changes = [_num(price_change_1h_pct), _num(price_change_24h_pct)]
    changes = [x for x in changes if x is not None]
    if changes:
        # Reward moderate positive momentum; penalize sharp positive/negative moves as volatility risk.
        ch = changes[-1]
        factors["market_momentum"] = _clamp(65 + ch * 1.0 - max(0, abs(ch) - 40) * 0.8)
        reasons["market_momentum"].append("Изменение цены: " + ", ".join(f"{x:+.1f}%" for x in changes) + " (динамика не является прогнозом)")
    b, s = _num(buys), _num(sells)
    if b is not None and s is not None and b >= 0 and s >= 0:
        total = b + s
        ratio = b / max(1.0, s)
        factors["trade_activity"] = _clamp(_log_scale(total, 5, 500) * 0.65 + min(35, ratio * 17.5))
        reasons["trade_activity"].append(f"Покупок/продаж: {int(b)}/{int(s)} за выбранный интервал")

    available = {k: v for k, v in factors.items() if v is not None}
    coverage = sum(WEIGHTS[k] for k in available)
    if coverage == 0:
        return {"status": "UNKNOWN", "score": None, "confidence": 0,
                "components": {LABELS[k]: None for k in WEIGHTS}, "factors": reasons,
                "notes": ["Недостаточно данных для оценки.", "Оценка не гарантирует безопасность или прибыль."]}
    raw = sum(WEIGHTS[k] * v for k, v in available.items()) / coverage
    notes = [f"Покрытие данных: {coverage}% из 100%; учтено {len(available)} из 7 факторов."]
    if coverage < 60:
        notes.append("Низкое покрытие: итоговый балл предварительный.")
    flags = list(risk_flags or [])
    if anti_rug_status == "RISK":
        raw = min(raw, 25)
        notes.append("Anti-Rug обнаружил критический риск: Gem Score ограничен 25.")
    elif anti_rug_status == "UNKNOWN":
        raw = min(raw, 69)
        notes.append("Anti-Rug не имеет достаточных данных: высокий балл недоступен.")
    if rugged:
        raw = 0
        notes.append("Токен помечен как rugged: балл равен 0.")
    if flags:
        raw = min(raw, 35)
        notes.append("Критические предупреждения: " + "; ".join(flags[:5]))
    score = round(_clamp(raw))
    status = "HIGH" if score >= 70 else "MEDIUM" if score >= 45 else "LOW"
    notes.append("Это объяснимая эвристическая оценка по доступным данным, не прогноз и не рекомендация покупать.")
    return {"status": status, "score": score, "confidence": coverage,
            "components": {LABELS[k]: round(v) if v is not None else None for k, v in factors.items()},
            "factors": reasons, "notes": notes}
