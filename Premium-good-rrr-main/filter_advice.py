"""Filter advice: which filters look too strict or too weak. Observational, not causal, not a forecast.

Too strict: rejection reasons whose rejected tokens often ran later (strategy_lab.reason_stats verdict
COSTLY). Safety reasons (RugCheck, Anti-Rug, mint/freeze authority, sellability, honeypot, rug) are
NEVER suggested for loosening. Too weak: among closed signals, the lower half of a feature (liquidity,
early score, unified score) is much worse than the upper half, so a higher minimum may help.
Needs MIN_SIDE signals per half; otherwise no advice. Settings are never changed.
"""
from __future__ import annotations
from statistics import median
from typing import Any

MIN_SIDE = 10
GAP_PP = 15.0
SAFETY_WORDS = ("rug", "honeypot", "mint", "freeze", "sellab", "scam", "authority", "безопас", "продаж", "дев", "dev", "wash", "duplicate", "unknown", "protocol")
FEATURES = (("liq", "ликвидность (мин. ликвидность)"), ("early", "Early score (мин. Early score)"),
            ("unified", "Unified Score (мин. Unified Score)"))


def _n(v: Any) -> float | None:
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def is_safety_reason(reason: str) -> bool:
    r = (reason or "").lower()
    return any(w in r for w in SAFETY_WORDS)


def too_strict(reason_rows: list[dict]) -> list[dict]:
    out = []
    for r in reason_rows or []:
        if r.get("verdict") != "COSTLY":
            continue
        if is_safety_reason(r.get("reason", "")):
            continue  # safety filters are never loosened on price statistics
        out.append({"filter": r["reason"], "runner_rate": r.get("runner_rate"), "dump_rate": r.get("dump_rate"),
                    "n": r.get("priced"), "text": f"Фильтр «{r['reason']}»: {r.get('runner_rate')}% отклонённых позже выросли в 2 раза и больше "
                    f"(упали вдвое {r.get('dump_rate')}%), n={r.get('priced')}. Возможно, слишком строгий; проверьте смягчение в Paper."})
    return out


def too_weak(signals: list[dict]) -> list[dict]:
    """signals: [{liq, early, unified, pnl_pct}] closed signals. Win = pnl_pct > 0."""
    out = []
    for key, label in FEATURES:
        rows = [(v, s["pnl_pct"]) for s in signals or [] for v in [_n(s.get(key))] if v is not None and _n(s.get("pnl_pct")) is not None]
        if len(rows) < MIN_SIDE * 2:
            continue
        cut = median(v for v, _ in rows)
        lo = [p for v, p in rows if v < cut]
        hi = [p for v, p in rows if v >= cut]
        if len(lo) < MIN_SIDE or len(hi) < MIN_SIDE:
            continue
        wr_lo, wr_hi = sum(p > 0 for p in lo) / len(lo) * 100, sum(p > 0 for p in hi) / len(hi) * 100
        if wr_hi - wr_lo >= GAP_PP:
            out.append({"filter": key, "cut": round(cut, 2), "win_rate_low": round(wr_lo, 1), "win_rate_high": round(wr_hi, 1),
                        "n_low": len(lo), "n_high": len(hi),
                        "text": f"{label}: ниже {cut:g} Win Rate {wr_lo:.0f}% (n={len(lo)}), выше {wr_hi:.0f}% (n={len(hi)}). "
                        "Возможно, фильтр слишком слабый; это наблюдение, а не доказательство причины."})
    return out


def advise(reason_rows: list[dict], signals: list[dict]) -> dict:
    strict, weak = too_strict(reason_rows), too_weak(signals)
    return {"status": "ADVISORY" if strict or weak else "NO_FINDINGS", "too_strict": strict, "too_weak": weak,
            "note": f"Наблюдения по прошлым данным (минимум {MIN_SIDE} на группу), не причинность и не прогноз. "
                    "Фильтры безопасности (RugCheck, Anti-Rug и подобные) никогда не предлагаются к смягчению. Настройки не менялись."}
