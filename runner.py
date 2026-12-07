"""Early Runner Detector: rule-based, NOT machine learning and NOT a forecast.

Uses real DexScreener pair fields, the Anti-Rug verdict, the optional flow.analyze() result and the
market regime. Anything missing is reported as unknown. Safety outranks momentum: a failed Anti-Rug
or RISK flow verdict can never produce a CANDIDATE, and unknown Anti-Rug caps the signal at WATCH.
"""
from __future__ import annotations
import time
from typing import Any

NOTE = "Правила по текущим данным, не прогноз: рост не гарантирован. Только аналитика и Paper."


def _n(v: Any) -> float | None:
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def detect(dex: dict, *, rug_ok: bool | None, flow_result: dict | None = None,
           regime_status: str = "UNKNOWN", now_ms: float | None = None,
           smart_holders: list[str] | None = None, dev_result: dict | None = None) -> dict:
    """smart_holders: names of tracked Smart Money wallets found among top holders (None = no wallet list
    or no holder data). dev_result: intel.dev_history() output (status CLEAR/WARN/RISK/UNKNOWN)."""
    ch = dex.get("priceChange") or {}
    tx = dex.get("txns") or {}
    b5, s5 = _n((tx.get("m5") or {}).get("buys")), _n((tx.get("m5") or {}).get("sells"))
    b1, s1 = _n((tx.get("h1") or {}).get("buys")), _n((tx.get("h1") or {}).get("sells"))
    vol5, vol1 = _n((dex.get("volume") or {}).get("m5")), _n((dex.get("volume") or {}).get("h1"))
    liq, fdv = _n((dex.get("liquidity") or {}).get("usd")), _n(dex.get("fdv"))
    m5, h1 = _n(ch.get("m5")), _n(ch.get("h1"))
    created = _n(dex.get("pairCreatedAt"))
    now_ms = time.time() * 1000 if now_ms is None else now_ms
    age_min = (now_ms - created) / 60000 if created else None

    sources = ["DexScreener"]
    reasons: list[str] = []
    risks: list[str] = []
    unknown: list[str] = []
    score = 0  # count of confirmed momentum factors out of `checked`
    checked = 0

    if _n(dex.get("priceUsd")) is None:
        return {"signal": "UNKNOWN", "confidence": "UNKNOWN", "reasons": [], "risks": [], "unknown": ["нет цены"],
                "factors": "0/0", "sources": sources, "note": NOTE}

    # volume acceleration: last 5m pace vs hourly average pace
    if vol5 is None or not vol1:
        unknown.append("нет данных по объёму для ускорения")
    else:
        checked += 1
        accel = vol5 / (vol1 / 12)
        if accel >= 2:
            score += 1
            reasons.append(f"ускорение объёма x{accel:.1f} к среднему за час")
        elif accel < 0.8:
            risks.append(f"объём замедляется (x{accel:.1f} к среднему за час)")

    # buyer growth: 5m buys pace vs hourly pace, and buy pressure
    if b5 is None or s5 is None or not b1:
        unknown.append("нет данных по числу покупок")
    else:
        checked += 1
        pace = b5 / (b1 / 12)
        ratio = b5 / max(1.0, s5)
        if pace >= 1.5 and ratio >= 1.5:
            score += 1
            reasons.append(f"покупок за 5 мин в x{pace:.1f} быстрее часового темпа, покупки/продажи {ratio:.1f}")
        elif ratio < 1:
            risks.append(f"продаж больше покупок за 5 мин ({int(b5)}/{int(s5)})")

    # transaction speed
    if b5 is not None and s5 is not None:
        checked += 1
        speed = (b5 + s5) / 5
        if speed >= 4:
            score += 1
            reasons.append(f"скорость транзакций {speed:.1f}/мин")
        elif speed < 1:
            risks.append(f"низкая скорость транзакций {speed:.1f}/мин")

    # liquidity depth and FDV relative to it
    if liq is None:
        unknown.append("ликвидность неизвестна")
    else:
        checked += 1
        if liq >= 15000:
            score += 1
            reasons.append(f"ликвидность ${liq:,.0f}")
        else:
            risks.append(f"тонкая ликвидность ${liq:,.0f}")
        if fdv and liq and fdv / liq > 40:
            risks.append(f"FDV ${fdv:,.0f} в {fdv / liq:.0f} раз больше ликвидности")
    if fdv is None:
        unknown.append("FDV неизвестен")

    # price move: positive, not already vertical
    if m5 is not None and h1 is not None:
        checked += 1
        if 0 < m5 and h1 < 150:
            score += 1
            reasons.append(f"цена растёт (5м {m5:+.0f}%, 1ч {h1:+.0f}%) без вертикального разгона")
        elif h1 >= 150:
            risks.append(f"уже вырос на {h1:.0f}% за час: поздний вход")
        elif m5 < -10:
            risks.append(f"падение {m5:.0f}% за 5 мин")
    else:
        unknown.append("нет данных по изменению цены")

    # age
    if age_min is None:
        unknown.append("возраст пары неизвестен")
    elif age_min > 720:
        risks.append(f"пара старше 12 ч ({age_min / 60:.0f} ч): это не ранний вход")
    elif age_min <= 180:
        reasons.append(f"ранний возраст пары {age_min:.0f} мин")

    # organic flow (optional, needs RPC)
    flow_status = (flow_result or {}).get("status")
    if flow_result is None or flow_status in (None, "UNKNOWN"):
        unknown.append("покупатели пула не проанализированы (нужен RPC, /flow)")
    else:
        sources.append("RPC pool transactions")
        checked += 1
        if flow_status == "RISK":
            risks.append("неорганичная активность: " + "; ".join((flow_result.get("flags") or [])[:2]))
        elif flow_status == "CLEAR":
            score += 1
            reasons.append(f"органичная активность: {flow_result.get('unique_buyers')} уникальных покупателей")
        else:
            risks.append("признаки неорганичности: " + "; ".join((flow_result.get("flags") or [])[:2]))

    # Smart Money: presence of tracked wallets among top holders (a snapshot, not a measured inflow)
    if smart_holders is None:
        unknown.append("Smart Money не проверен (нет списка кошельков или данных о холдерах)")
    else:
        sources.append("tracked wallets / RugCheck holders")
        if smart_holders:
            checked += 1
            score += 1
            reasons.append("среди топ-холдеров отслеживаемые кошельки: " + ", ".join(smart_holders[:3])
                           + " (срез, не измеренный приток)")

    # Dev activity from history and creator balance
    dev_status = (dev_result or {}).get("status")
    if dev_result is None or dev_status == "UNKNOWN":
        unknown.append("история и активность дева неизвестны")
    else:
        sources.append("dev history")
        for note in (dev_result.get("notes") or [])[:2]:
            if dev_status in ("WARN", "RISK"):
                risks.append("дев: " + note)
        if dev_status == "CLEAR":
            checked += 1
            score += 1
            reasons.append("история дева без тревожных признаков")

    if regime_status in ("BEARISH", "LOW_LIQUIDITY", "HIGH_VOLATILITY"):
        risks.append(f"рыночный режим {regime_status}")
    elif regime_status == "UNKNOWN":
        unknown.append("рыночный режим неизвестен")

    # verdict: safety first
    if rug_ok is False:
        risks.insert(0, "Anti-Rug: не проходит фильтры")
        signal = "AVOID"
    elif flow_status == "RISK" or dev_status == "RISK":
        signal = "AVOID"
    else:
        if rug_ok is None:
            unknown.append("Anti-Rug не проверен (нет отчёта RugCheck)")
        else:
            sources.append("RugCheck")
        if checked < 3:
            signal = "UNKNOWN"
        elif score >= 4 and len(risks) <= 1 and rug_ok and dev_status != "WARN":
            signal = "CANDIDATE"
        elif score >= 2:
            signal = "WATCH"
        else:
            signal = "NO_SIGNAL"
    if signal == "UNKNOWN":
        confidence = "UNKNOWN"
    else:
        # confidence = share of checks that had data, lowered by missing safety/organic data
        confidence = "HIGH" if checked >= 6 and not unknown else "MEDIUM" if checked >= 4 else "LOW"
        if rug_ok is None and confidence == "HIGH":
            confidence = "MEDIUM"
    return {"signal": signal, "confidence": confidence, "reasons": reasons, "risks": risks, "unknown": unknown,
            "factors": f"{score}/{checked}", "sources": sources, "note": NOTE}
