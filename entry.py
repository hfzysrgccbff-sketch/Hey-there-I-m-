"""Rule-based entry assessment (NOT machine learning, NOT a forecast).

Inputs are real DexScreener pair fields plus the market regime and the Anti-Rug verdict. Missing
data is reported as unknown and blocks a favorable verdict. Price levels are implied from the
reported price changes, not from candles, so the distance to the local high is unknown.
"""
from __future__ import annotations
from typing import Any


def _n(v: Any) -> float | None:
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def _implied(price: float | None, change_pct: float | None) -> float | None:
    if not price or change_pct is None or change_pct <= -100:
        return None
    return price / (1 + change_pct / 100)


def assess(dex: dict, *, rug_ok: bool | None, regime_tags: list[str] | None = None, regime_status: str = "UNKNOWN") -> dict:
    price = _n(dex.get("priceUsd"))
    ch = dex.get("priceChange") or {}
    m5, h1, h6 = _n(ch.get("m5")), _n(ch.get("h1")), _n(ch.get("h6"))
    tx = dex.get("txns") or {}
    b5, s5 = _n((tx.get("m5") or {}).get("buys")), _n((tx.get("m5") or {}).get("sells"))
    b1, s1 = _n((tx.get("h1") or {}).get("buys")), _n((tx.get("h1") or {}).get("sells"))
    liq = _n((dex.get("liquidity") or {}).get("usd"))
    vol5, vol1 = _n((dex.get("volume") or {}).get("m5")), _n((dex.get("volume") or {}).get("h1"))
    tags = regime_tags or []

    pros: list[str] = []
    cons: list[str] = []
    unknown: list[str] = []
    risk = 0

    if price is None:
        return {"verdict": "UNKNOWN", "risk": "UNKNOWN", "pros": [], "cons": [], "unknown": ["нет цены"],
                "zone": None, "scenarios": [], "note": NOTE}

    # safety first: critical checks outrank momentum
    if rug_ok is False:
        cons.append("Anti-Rug: не проходит фильтры")
        risk += 100
    elif rug_ok is None:
        unknown.append("Anti-Rug не проверен (нет отчёта RugCheck)")
    else:
        pros.append("Anti-Rug: проходит фильтры")

    if liq is None:
        unknown.append("ликвидность неизвестна")
    elif liq < 5000:
        cons.append(f"низкая ликвидность ${liq:,.0f}: большое проскальзывание")
        risk += 3
    elif liq >= 25000:
        pros.append(f"ликвидность ${liq:,.0f}")

    if b5 is not None and s5 is not None and b5 + s5 >= 10:
        ratio = b5 / max(1.0, s5)
        if ratio >= 1.3:
            pros.append(f"покупки преобладают за 5 мин ({b5:.0f}/{s5:.0f})")
        elif ratio <= 0.8:
            cons.append(f"продажи преобладают за 5 мин ({b5:.0f}/{s5:.0f})")
            risk += 2
    else:
        unknown.append("мало сделок за 5 мин для оценки потока")
    if b1 is not None and s1 is not None and b1 + s1 >= 30 and s1 > b1 * 1.2:
        cons.append(f"за час продаж больше покупок ({b1:.0f}/{s1:.0f})")
        risk += 1

    if vol5 is not None and vol1 and vol1 > 0:
        accel = vol5 * 12 / vol1
        if accel >= 1.5:
            pros.append(f"объём ускоряется: 5-мин темп в {accel:.1f}× выше часового")
        elif accel <= 0.5:
            cons.append("объём затухает относительно часового")
            risk += 1
    else:
        unknown.append("объём 5м/1ч неизвестен")

    extended = False
    if h1 is not None and h1 >= 150:
        extended = True
        cons.append(f"сильно растянут: {h1:+.0f}% за час (высок риск входа на вершине)")
        risk += 3
    elif h1 is not None and h1 >= 60:
        cons.append(f"заметный рост {h1:+.0f}% за час")
        risk += 1
    if m5 is not None and m5 >= 25:
        cons.append(f"{m5:+.0f}% за 5 мин: погоня за свечой")
        risk += 2
    if m5 is not None and m5 <= -15:
        cons.append(f"падение {m5:+.0f}% за 5 мин")
        risk += 2
    if h1 is None or m5 is None:
        unknown.append("динамика цены неполная")
    unknown.append("расстояние до локального максимума неизвестно (нет свечей)")

    if "HIGH_VOLATILITY" in tags:
        cons.append("рынок: высокая волатильность")
        risk += 1
    if "LOW_LIQUIDITY" in tags:
        cons.append("рынок: низкая ликвидность новых пар")
        risk += 1
    if regime_status == "BEARISH":
        cons.append("рынок: медвежье состояние")
        risk += 1
    elif regime_status == "BULLISH":
        pros.append("рынок: бычье состояние")

    p5, p1h = _implied(price, m5), _implied(price, h1)
    zone = None
    if rug_ok is not False:
        if extended and p5:
            lo, hi = min(p5, price), max(p5, price)
            zone = {"low": lo, "high": hi, "basis": "цена 5 минут назад → текущая (ожидание отката)"}
        elif p5:
            lo, hi = min(p5, price), max(p5, price)
            zone = {"low": lo, "high": hi, "basis": "диапазон последних 5 минут"}

    critical_unknown = rug_ok is None or liq is None
    level = "HIGH" if risk >= 6 else "MEDIUM" if risk >= 3 else "LOW"
    if rug_ok is False or risk >= 8:
        verdict = "AVOID"
    elif critical_unknown:
        verdict = "UNKNOWN"
    elif extended or risk >= 4 or len(pros) < 2:
        verdict = "WAIT"
    else:
        verdict = "FAVORABLE"
    scenarios = []
    if verdict in ("FAVORABLE", "WAIT") and zone:
        scenarios.append(f"откат к зоне ${zone['low']:.8g}–${zone['high']:.8g} с сохранением покупок — вход осмысленнее")
        scenarios.append("продолжение роста без отката — риск догонять; решение за вами и только в Paper")
    if verdict == "AVOID":
        scenarios.append("вход не рекомендуется, пока не исчезнут критические факторы")
    return {"verdict": verdict, "risk": level, "pros": pros, "cons": cons, "unknown": unknown,
            "zone": zone, "scenarios": scenarios, "note": NOTE}


NOTE = ("Правила по текущим данным DexScreener, не ML и не прогноз. Автопокупки нет: только аналитика и Paper Trading.")
