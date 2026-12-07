"""Расширенный explainable Anti-Rug анализ данных RugCheck.

Не делает сетевых запросов: принимает исходный отчёт провайдера. Отсутствующие
поля остаются UNKNOWN; отсутствие флага не трактуется как доказательство безопасности.
"""
from __future__ import annotations
from typing import Any


def _num(value: Any) -> float | None:
    try:
        n = float(value)
        return n if n == n and n not in (float("inf"), float("-inf")) else None
    except (TypeError, ValueError):
        return None


def _authority(report: dict, key: str) -> str:
    if key not in report:
        return "UNKNOWN"
    # В Solana/RugCheck null означает, что authority отозвана.
    return "REVOKED" if report.get(key) in (None, "") else "ACTIVE"


def analyze(report: dict | None, *, liquidity_usd: float | None = None,
            previous_liquidity_usd: float | None = None) -> dict:
    if not isinstance(report, dict) or not report:
        return {"status": "UNKNOWN", "score": None, "coverage": 0,
                "checks": {}, "flags": [], "notes": ["Отчёт RugCheck недоступен"]}

    checks: dict[str, dict] = {}
    flags: list[dict] = []

    def add(key: str, status: str, note: str, value=None):
        checks[key] = {"status": status, "value": value, "note": note}
        if status in ("WARN", "RISK"):
            flags.append({"severity": status, "code": key, "message": note})

    for key, label in (("mintAuthority", "Mint Authority"), ("freezeAuthority", "Freeze Authority")):
        state = _authority(report, key)
        status = {"ACTIVE": "RISK" if key == "freezeAuthority" else "WARN",
                  "REVOKED": "CLEAR", "UNKNOWN": "UNKNOWN"}[state]
        add(key, status, f"{label}: " + {"ACTIVE": "активна", "REVOKED": "отозвана", "UNKNOWN": "нет поля в отчёте"}[state], state)

    holders = report.get("topHolders")
    if isinstance(holders, list) and holders:
        known = report.get("knownAccounts") or {}
        shares = []
        insider_pct = 0.0
        suspicious = []
        for holder in holders:
            if not isinstance(holder, dict):
                continue
            address = str(holder.get("owner") or holder.get("address") or "")
            pct = _num(holder.get("pct"))
            if pct is None:
                continue
            account = known.get(address) or {}
            kind = str(account.get("type") or "").upper()
            if kind not in {"AMM", "CEX", "PROTOCOL"}:
                shares.append(pct)
            if holder.get("insider"):
                insider_pct += pct
                suspicious.append(address)
        shares.sort(reverse=True)
        top1 = shares[0] if shares else None
        top10 = sum(shares[:10]) if shares else None
        if top1 is None:
            add("holder_concentration", "UNKNOWN", "Доли держателей не удалось прочитать")
        else:
            st = "RISK" if top1 >= 30 or (top10 is not None and top10 >= 70) else "WARN" if top1 >= 15 or (top10 is not None and top10 >= 50) else "CLEAR"
            add("holder_concentration", st, f"Концентрация: топ-1 {top1:.1f}%, топ-10 {top10:.1f}% (без известных пулов/бирж)", {"top1_pct": round(top1, 2), "top10_pct": round(top10, 2)})
        st = "RISK" if insider_pct >= 20 else "WARN" if insider_pct > 0 else "CLEAR"
        add("insider_holders", st, f"RugCheck пометил инсайдеров: {insider_pct:.1f}% supply", {"pct": round(insider_pct, 2), "wallets": suspicious[:20]})
    else:
        add("holder_concentration", "UNKNOWN", "Нет списка topHolders")
        add("insider_holders", "UNKNOWN", "Нет данных для проверки insider holders")

    markets = report.get("markets")
    lp_values = [_num(((m or {}).get("lp") or {}).get("lpLockedPct")) for m in markets or [] if isinstance(m, dict)]
    lp_values = [v for v in lp_values if v is not None]
    if lp_values:
        lp = max(lp_values)
        st = "RISK" if lp < 20 else "WARN" if lp < 70 else "CLEAR"
        add("liquidity_lock", st, f"Максимальная доля LP lock/burn по рынкам: {lp:.1f}%", round(lp, 2))
    else:
        add("liquidity_lock", "UNKNOWN", "Нет подтверждённых данных LP lock в markets")

    if liquidity_usd is not None and liquidity_usd > 0:
        if previous_liquidity_usd and previous_liquidity_usd > 0:
            change = (liquidity_usd / previous_liquidity_usd - 1) * 100
            st = "RISK" if change <= -50 else "WARN" if change <= -25 else "CLEAR"
            add("liquidity_change", st, f"Изменение ликвидности между снимками: {change:+.1f}%", round(change, 2))
        else:
            add("liquidity_change", "UNKNOWN", "Нет предыдущего снимка ликвидности для сравнения", round(liquidity_usd, 2))
    else:
        add("liquidity_change", "UNKNOWN", "Текущая ликвидность не передана")

    if "rugged" in report:
        st = "RISK" if report.get("rugged") else "CLEAR"
        add("rugged_flag", st, "RugCheck помечает токен как rugged" if report.get("rugged") else "RugCheck не помечает токен как rugged")
    else:
        add("rugged_flag", "UNKNOWN", "Поле rugged отсутствует")

    risk_items = report.get("risks")
    if isinstance(risk_items, list):
        critical = [r for r in risk_items if isinstance(r, dict) and str(r.get("level", r.get("severity", ""))).lower() in {"danger", "critical"}]
        warning = [r for r in risk_items if isinstance(r, dict) and str(r.get("level", r.get("severity", ""))).lower() in {"warn", "warning", "moderate"}]
        st = "RISK" if critical else "WARN" if warning else "CLEAR"
        labels = [str(r.get("name") or r.get("description") or "неизвестный риск") for r in (critical + warning)[:8]]
        add("provider_risks", st, "Риски RugCheck: " + (", ".join(labels) if labels else "опасных пунктов в полученном списке нет"), {"critical": len(critical), "warning": len(warning)})
    else:
        add("provider_risks", "UNKNOWN", "Список risks отсутствует")

    statuses = [c["status"] for c in checks.values()]
    coverage = round(sum(s != "UNKNOWN" for s in statuses) / len(statuses) * 100)
    if "RISK" in statuses:
        overall = "RISK"
    elif "WARN" in statuses:
        overall = "WARN"
    elif coverage < 70:
        overall = "UNKNOWN"
    else:
        overall = "CLEAR"

    # Risk score is an explainable heuristic, not a probability.
    weights = {"mintAuthority": 12, "freezeAuthority": 18, "holder_concentration": 18,
               "insider_holders": 14, "liquidity_lock": 16, "liquidity_change": 10,
               "rugged_flag": 20, "provider_risks": 16}
    penalties = {"CLEAR": 0, "WARN": 0.5, "RISK": 1.0}
    available_weight = sum(weights[k] for k, c in checks.items() if c["status"] != "UNKNOWN")
    risk_score = round(sum(weights[k] * penalties[c["status"]] for k, c in checks.items() if c["status"] != "UNKNOWN") / available_weight * 100) if available_weight else None
    notes = [c["note"] for c in checks.values() if c["status"] in ("WARN", "RISK", "UNKNOWN")]
    notes.append("Эвристическая оценка риска по доступному отчёту; не является гарантией безопасности или инвестиционной рекомендацией.")
    return {"status": overall, "score": risk_score, "coverage": coverage,
            "checks": checks, "flags": flags, "notes": notes}
