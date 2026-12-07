"""Scanner diagnostics and evidence-based, human-approved setting proposals (Runner / Classic).

Nothing here changes settings on its own: propose() only writes a PENDING row; apply_proposal() runs
only after an explicit decision, validates every value first, journals before/after and rolls back on failure.
Price growth after a rejection is *potential*, never reported as realized profit.
"""
from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone

MODES = ("runner", "classic")
PERIODS = (20, 60, 1440)
# Only non-protective thresholds can be proposed. Safety limits (risk score, holder concentration,
# authorities, LP lock, rug/anti-rug/sellability/wash toggles) are never touched by the AI.
ALLOWED_KEYS = {
    "MIN_LIQUIDITY_USD", "MIN_AGE_MINUTES", "MAX_AGE_HOURS", "MIN_VOLUME_5M_USD", "MIN_TXNS_5M",
    "MIN_BUYERS_5M", "MIN_MCAP_USD", "MAX_MCAP_USD", "MIN_EARLY_SCORE", "MIN_UNIFIED_SCORE",
    "SL_PCT", "TP1_PCT", "TP2_PCT", "TP3_PCT",
}
# Hard floors/ceilings per mode: even a manual edit cannot go outside them.
SAFE_BOUNDS = {
    "runner": {"MIN_LIQUIDITY_USD": (1000, 1e9), "MIN_VOLUME_5M_USD": (200, 1e9), "MIN_TXNS_5M": (4, 10000),
               "MIN_BUYERS_5M": (2, 10000), "MIN_AGE_MINUTES": (0, 600), "MAX_AGE_HOURS": (1, 48),
               "MIN_EARLY_SCORE": (20, 100), "MIN_UNIFIED_SCORE": (0, 100), "SL_PCT": (5, 60)},
    "classic": {"MIN_LIQUIDITY_USD": (5000, 1e9), "MIN_VOLUME_5M_USD": (1000, 1e9), "MIN_TXNS_5M": (10, 10000),
                "MIN_BUYERS_5M": (6, 10000), "MIN_AGE_MINUTES": (5, 1440), "MAX_AGE_HOURS": (1, 720),
                "MIN_EARLY_SCORE": (20, 100), "MIN_UNIFIED_SCORE": (30, 100), "SL_PCT": (5, 50)},
}
# reject reason -> (settings, direction); None = protective, never loosened by the AI.
REASON_RULES = {
    "TOO_YOUNG": (("MIN_AGE_MINUTES",), "down"),
    "TOO_OLD": (("MAX_AGE_HOURS",), "up"),
    "LIQUIDITY_OR_VOLUME": (("MIN_LIQUIDITY_USD", "MIN_VOLUME_5M_USD"), "down"),
    "ACTIVITY": (("MIN_TXNS_5M", "MIN_BUYERS_5M"), "down"),
    "EARLY_SCORE": (("MIN_EARLY_SCORE",), "down"),
    "UNIFIED_SCORE": (("MIN_UNIFIED_SCORE",), "down"),
}
PROTECTED_REASONS = {"RUGCHECK", "ANTI_RUG", "SELLABILITY", "WASH_TRADING", "DUPLICATE_STRONG", "PROTOCOL", "BLACKLIST", "SAFETY"}
MISSING_REASONS = {"AGE_UNKNOWN", "UNIFIED_UNKNOWN"}
MIN_SAMPLE, RUNNER_RATE_MIN, DUMP_RATE_MAX = 10, 20.0, 40.0
CLOCK_SKEW_MIN = 5.0


def iso_now(): return datetime.now(timezone.utc).isoformat()


def mode_of_filters(max_age_hours) -> str:
    """Runner = early pairs (max age up to 6h), Classic = more mature pairs."""
    try: return "runner" if float(max_age_hours) <= 6 else "classic"
    except (TypeError, ValueError): return "classic"


def parse_ts(v):
    """datetime (UTC) from ISO string (with/without Z or tz), epoch seconds or milliseconds (number or numeric string)."""
    if v is None or isinstance(v, bool): return None
    try:
        if isinstance(v, (int, float)) or (isinstance(v, str) and v.strip().replace(".", "", 1).isdigit()):
            x = float(v)
            if x <= 0: return None
            if x > 1e11: x /= 1000.0
            if x < 1e8: return None
            return datetime.fromtimestamp(x, timezone.utc)
        s = str(v).strip()
        if not s: return None
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc))
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def classify_pool_age(created_at, min_age: float, max_age: float, now=None):
    """(reason, age_minutes). Missing/invalid -> AGE_UNKNOWN, never 'old'. age==min or age==max is OK."""
    dt = parse_ts(created_at)
    if dt is None: return "AGE_UNKNOWN", None
    age = ((now or datetime.now(timezone.utc)) - dt).total_seconds() / 60
    if age < -CLOCK_SKEW_MIN: return "AGE_UNKNOWN", None
    age = max(age, 0.0)
    if age < min_age: return "TOO_YOUNG", age
    if age > max_age: return "TOO_OLD", age
    return "OK", age


# ---------------------------------------------------------------- events & statistics
def record_event(conn, kind: str, mint: str, mode: str = "all", reason: str = "", age=None, price=None, liquidity=None, detail: str = ""):
    conn.execute("INSERT INTO scan_diagnostics(ts,mint,reason,mode,age_minutes,price,liquidity,detail,kind) VALUES(?,?,?,?,?,?,?,?,?)",
                 (iso_now(), mint or "?", reason or kind, mode or "all", age, price, liquidity, detail[:300], kind))


def _since(minutes): return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


def diagnostics(conn, minutes: int, mode: str | None = None) -> dict:
    """Statistics for events whose timestamp falls in the last `minutes` (real time window, no row limit)."""
    since = _since(minutes)
    mc, mp = ("AND (mode=? OR mode='all')", (mode,)) if mode else ("", ())
    def cnt(kind, extra="", p=()):
        return conn.execute(f"SELECT COUNT(DISTINCT mint) FROM scan_diagnostics WHERE ts>=? AND kind=? {mc} {extra}", (since, kind, *mp, *p)).fetchone()[0]
    mm = ("AND mode=?", (mode,)) if mode else ("", ())
    def cnt_m(kind, extra="", p=()):
        return conn.execute(f"SELECT COUNT(DISTINCT mint) FROM scan_diagnostics WHERE ts>=? AND kind=? {mm[0]} {extra}", (since, kind, *mm[1], *p)).fetchone()[0]
    found, pending = cnt("FOUND"), cnt("PENDING")
    checked, passed, signals = cnt_m("CHECKED"), cnt_m("PASSED"), cnt_m("SIGNAL")
    rejected = cnt_m("REJECTED")
    ph = ",".join("?" * len(MISSING_REASONS))
    missing = cnt_m("REJECTED", f"AND reason IN ({ph})", tuple(MISSING_REASONS))
    rows = conn.execute(f"SELECT reason,COUNT(DISTINCT mint) n FROM scan_diagnostics WHERE ts>=? AND kind='REJECTED' {mm[0]} GROUP BY reason ORDER BY n DESC", (since, *mm[1])).fetchall()
    events = conn.execute(f"SELECT COUNT(*) FROM scan_diagnostics WHERE ts>=? AND kind='REJECTED' {mm[0]}", (since, *mm[1])).fetchone()[0]
    retries = conn.execute(f"SELECT COUNT(DISTINCT mint) FROM scan_diagnostics WHERE ts>=? AND kind='RETRY' {mm[0]}", (since, *mm[1])).fetchone()[0]
    api_rows = conn.execute("SELECT source,COUNT(*) FROM api_errors WHERE ts>=? GROUP BY source ORDER BY 2 DESC", (since,)).fetchall()
    tot = sum(r[1] for r in rows)
    verdicts = {r[0]: r[1] for r in conn.execute("SELECT verdict,COUNT(*) FROM scan_feed WHERE last_seen>=? GROUP BY verdict", (since,))}
    return {
        "minutes": minutes, "mode": mode or "all",
        "found": found, "checked": checked, "rejected": rejected, "passed": passed,
        "pending": pending, "signals": signals, "missing_data": missing, "age_retries": retries,
        "pass_pct": round(100 * passed / checked, 1) if checked else 0.0,
        "api_errors": sum(r[1] for r in api_rows), "api_errors_by_source": {r[0]: r[1] for r in api_rows},
        "rejected_by_reason": [{"reason": r[0], "count": r[1], "pct": round(100 * r[1] / tot, 1) if tot else 0} for r in rows],
        "observed_pairs": conn.execute("SELECT COUNT(*) FROM scan_feed WHERE last_seen>=?", (since,)).fetchone()[0],
        "diagnostic_events": events, "verdicts": verdicts,
    }


def all_stats(conn) -> dict:
    return {m: {str(p): diagnostics(conn, p, m) for p in PERIODS} for m in MODES}


def problem_tokens(conn, mode: str | None = None, limit: int = 20) -> list[dict]:
    """Tokens needing attention: unknown age / missing data, and rejected tokens whose price later reached >=2x (potential only)."""
    since = _since(1440 * 3)
    out = []
    mc, mp = ("AND mode=?", (mode,)) if mode else ("", ())
    for r in conn.execute(f"SELECT mint,reason,MAX(ts) FROM scan_diagnostics WHERE kind='REJECTED' AND reason IN ('AGE_UNKNOWN','UNIFIED_UNKNOWN') AND ts>=? {mc} GROUP BY mint ORDER BY 3 DESC LIMIT ?", (since, *mp, limit)):
        out.append({"mint": r[0], "problem": r[1], "kind": "MISSING_DATA", "ts": r[2]})
    try:
        for r in _outcomes(conn, mode, since)[:]:
            if r["peak"] and r["reject"] and r["peak"] / r["reject"] >= 2:
                out.append({"mint": r["mint"], "problem": r["reason"], "kind": "MISSED_POTENTIAL",
                            "potential_x": round(r["peak"] / r["reject"], 2), "note": "потенциал, не прибыль"})
    except Exception:
        pass
    return out[:limit * 2]


# ---------------------------------------------------------------- evidence
def _outcomes(conn, mode, since):
    mc, mp = ("AND d.mode=?", (mode,)) if mode else ("", ())
    rows = conn.execute(
        "SELECT d.mint,d.reason,r.reject_price,r.peak_price,r.current_price,r.liquidity,r.age_minutes FROM "
        "(SELECT mint,mode,reason,MAX(ts) ts FROM scan_diagnostics WHERE kind='REJECTED' AND ts>=? GROUP BY mint,mode) d "
        f"JOIN scan_rejections r ON r.mint=d.mint WHERE 1=1 {mc}", (since, *mp)).fetchall()
    return [{"mint": x[0], "reason": x[1], "reject": x[2], "peak": x[3], "current": x[4], "liq": x[5], "age": x[6]} for x in rows]


def rejection_outcomes(conn, mode: str, days: int = 7) -> dict:
    """Per reason: priced sample, share that reached 2x/3x/5x/10x (potential) and share that dropped >=50%."""
    res = {}
    for o in _outcomes(conn, mode, _since(days * 1440)):
        b = res.setdefault(o["reason"], {"total": 0, "priced": 0, "x2": 0, "x3": 0, "x5": 0, "x10": 0, "dump50": 0})
        b["total"] += 1
        if not o["reject"] or o["reject"] <= 0: continue
        b["priced"] += 1
        pk = (o["peak"] or 0) / o["reject"]
        for n in (2, 3, 5, 10):
            if pk >= n: b[f"x{n}"] += 1
        if o["current"] and o["current"] / o["reject"] <= 0.5: b["dump50"] += 1
    for b in res.values():
        p = b["priced"]
        b["runner_rate_pct"] = round(100 * b["x2"] / p, 1) if p else None
        b["dump_rate_pct"] = round(100 * b["dump50"] / p, 1) if p else None
        b["kind"] = "potential_not_realized_profit"
    return res


def trade_summary(closed: list[dict]) -> dict:
    """Realized results only (closed trades supplied by the caller, already net of Paper fees/TP/SL)."""
    p = [float(t["pnl_pct"]) for t in closed if t.get("pnl_pct") is not None]
    w = [x for x in p if x > 0]
    return {"closed": len(p), "wins": len(w), "win_rate_pct": round(100 * len(w) / len(p), 1) if p else None,
            "avg_pnl_pct": round(sum(p) / len(p), 2) if p else None, "total_pnl_pct": round(sum(p), 1) if p else 0.0,
            "kind": "realized"}


# ---------------------------------------------------------------- proposals
def _round_for(key, v, kind):
    if kind == "int" or key.endswith(("_MINUTES", "_HOURS")): return int(round(v))
    return round(v, 0) if v >= 1000 else round(v, 2)


def clean_value(key: str, value, specs: dict, mode: str):
    """Validate one value (type, range, AI-allowed key, per-mode safe bounds). Raises ValueError."""
    if key not in ALLOWED_KEYS: raise ValueError(f"{key}: параметр защиты или недоступен для изменения ИИ")
    if key not in specs: raise ValueError(f"Неизвестная настройка: {key}")
    kind, lo, hi, _ = specs[key]
    try: num = float(value)
    except (TypeError, ValueError): raise ValueError(f"{key}: ожидается число")
    if num != num or not lo <= num <= hi: raise ValueError(f"{key}: допустимо от {lo:g} до {hi:g}")
    blo, bhi = SAFE_BOUNDS.get(mode, {}).get(key, (lo, hi))
    if not blo <= num <= bhi: raise ValueError(f"{key}: для режима {mode} допустимо от {blo:g} до {bhi:g}")
    return int(num) if kind == "int" else num


def propose(conn, mode: str, settings: dict, closed_trades: list[dict] | None = None, specs: dict | None = None) -> dict:
    """Creates a PENDING proposal for one mode from this mode's own data. Never applies anything."""
    if mode not in MODES: raise ValueError("mode must be runner or classic")
    specs = specs or {}
    out = rejection_outcomes(conn, mode)
    real = trade_summary([t for t in (closed_trades or []) if t.get("mode") == mode])
    stats = diagnostics(conn, 1440, mode)
    blocked = real["closed"] >= MIN_SAMPLE and (real["avg_pnl_pct"] or 0) < 0
    changes, notes, protected = {}, [], []
    if blocked:
        notes.append(f"Реальные закрытые сделки режима в минусе ({real['avg_pnl_pct']}% в среднем, n={real['closed']}): ослабление фильтров не предлагается.")
    for reason, o in sorted(out.items(), key=lambda kv: -kv[1]["total"]):
        if reason in PROTECTED_REASONS:
            protected.append({"reason": reason, "total": o["total"], "note": "защита от скама, ИИ её не ослабляет"})
            continue
        rule = REASON_RULES.get(reason)
        if not rule or blocked: continue
        if o["priced"] < MIN_SAMPLE:
            notes.append(f"{reason}: мало данных с ценой ({o['priced']}/{MIN_SAMPLE}).")
            continue
        if o["runner_rate_pct"] < RUNNER_RATE_MIN or o["dump_rate_pct"] > DUMP_RATE_MAX:
            notes.append(f"{reason}: фильтр похож на оправданный (2x у {o['runner_rate_pct']}%, падение -50% у {o['dump_rate_pct']}%).")
            continue
        keys, direction = rule
        for k in keys:
            if k not in settings or k in changes: continue
            cur = float(settings[k]); kind = (specs.get(k) or ("float",))[0]
            new = cur * (0.5 if k == "MIN_AGE_MINUTES" else 0.8 if direction == "down" else 1.25)
            new = _round_for(k, new, kind)
            lo, hi = SAFE_BOUNDS.get(mode, {}).get(k, (-1e18, 1e18))
            new = min(max(new, lo), hi)
            if new == cur: continue
            changes[k] = {"current": settings[k], "suggested": new,
                          "reason": f"{reason}: отклонено {o['priced']} токенов с ценой, 2x достигли {o['runner_rate_pct']}% "
                                    f"(3x:{o['x3']}, 5x:{o['x5']}, 10x:{o['x10']}), упали на 50%+ {o['dump_rate_pct']}%. Это потенциал, не прибыль."}
    unk = next((x["count"] for x in stats["rejected_by_reason"] if x["reason"] == "AGE_UNKNOWN"), 0)
    if unk: notes.append(f"AGE_UNKNOWN: {unk} токенов без даты создания пары (проблема данных, не настройки; повторная проверка включена).")
    rationale = (f"[{mode}] за 24ч: найдено {stats['found']}, проверено {stats['checked']}, отклонено {stats['rejected']}, "
                 f"сигналов {stats['signals']}. Предложений: {len(changes)}. Настройки не меняются без вашего подтверждения.")
    evidence = {"mode": mode, "stats_24h": stats, "rejection_outcomes": out, "realized": real, "protected": protected, "notes": notes}
    conn.execute("UPDATE ai_proposals SET status='EXPIRED',decided_at=? WHERE mode=? AND status='PENDING'", (iso_now(), mode))
    cur = conn.execute("INSERT INTO ai_proposals(created_at,mode,status,changes_json,rationale,evidence_json) VALUES(?,?, 'PENDING',?,?,?)",
                       (iso_now(), mode, json.dumps(changes), rationale, json.dumps(evidence, ensure_ascii=False)))
    journal(conn, cur.lastrowid, mode, "ai", "PROPOSED", {}, {k: v["suggested"] for k, v in changes.items()}, rationale)
    return {"id": cur.lastrowid, "mode": mode, "status": "PENDING", "changes": changes, "rationale": rationale, "evidence": evidence}


def _row(conn, sql, p):
    cur = conn.execute(sql, p); r = cur.fetchone()
    if not r: return None
    return dict(r) if hasattr(r, "keys") else dict(zip([x[0] for x in cur.description], r))


def get_proposal(conn, pid):
    d = _row(conn, "SELECT * FROM ai_proposals WHERE id=?", (pid,))
    if not d: return None
    d["changes"] = json.loads(d.pop("changes_json")); d["evidence"] = json.loads(d.pop("evidence_json")); return d


def list_proposals(conn, mode=None, limit=30):
    sql, p = "SELECT id FROM ai_proposals" + (" WHERE mode=?" if mode else "") + " ORDER BY id DESC LIMIT ?", ((mode,) if mode else ()) + (limit,)
    return [get_proposal(conn, r[0]) for r in conn.execute(sql, p).fetchall()]


def journal(conn, pid, mode, actor, action, before, after, detail=""):
    conn.execute("INSERT INTO ai_settings_history(proposal_id,ts,mode,actor,action,before_json,after_json,detail) VALUES(?,?,?,?,?,?,?,?)",
                 (pid, iso_now(), mode, str(actor), action, json.dumps(before), json.dumps(after), detail[:500]))


def history(conn, mode=None, limit=50):
    sql = "SELECT id,proposal_id,ts,mode,actor,action,before_json,after_json,detail FROM ai_settings_history" + (" WHERE mode=?" if mode else "") + " ORDER BY id DESC LIMIT ?"
    rows = conn.execute(sql, ((mode,) if mode else ()) + (limit,)).fetchall()
    return [{"id": r[0], "proposal_id": r[1], "ts": r[2], "mode": r[3], "actor": r[4], "action": r[5],
             "before": json.loads(r[6]), "after": json.loads(r[7]), "detail": r[8]} for r in rows]


def edit_value(conn, pid, key, value, actor, specs):
    """Manual override of a suggested value; validated immediately."""
    p = get_proposal(conn, pid)
    if not p or p["status"] != "PENDING": raise ValueError("Предложение не найдено или уже обработано")
    if key not in p["changes"]: raise ValueError(f"{key} нет в предложении")
    v = clean_value(key, value, specs, p["mode"])
    old = p["changes"][key]["suggested"]
    p["changes"][key]["suggested"] = v; p["changes"][key]["edited"] = True
    conn.execute("UPDATE ai_proposals SET changes_json=? WHERE id=?", (json.dumps(p["changes"]), pid))
    journal(conn, pid, p["mode"], actor, "EDITED", {key: old}, {key: v}, "ручное значение")
    return v


def reject_proposal(conn, pid, actor):
    p = get_proposal(conn, pid)
    if not p or p["status"] != "PENDING": raise ValueError("Предложение не найдено или уже обработано")
    conn.execute("UPDATE ai_proposals SET status='REJECTED',decided_at=?,actor=? WHERE id=?", (iso_now(), str(actor), pid))
    journal(conn, pid, p["mode"], actor, "REJECTED", {}, {}, "отклонено пользователем")


def apply_proposal(conn, pid, actor, get_current, set_many, specs, keys=None, overrides=None) -> dict:
    """Explicit-confirmation apply. keys = subset to apply (None = all), overrides = {key: manual value}.
    All values are validated BEFORE anything is written; on failure the previous values are restored."""
    p = get_proposal(conn, pid)
    if not p or p["status"] != "PENDING": raise ValueError("Предложение не найдено или уже обработано")
    chosen = list(p["changes"]) if keys is None else [k for k in keys if k in p["changes"]]
    if not chosen: raise ValueError("Не выбрано ни одного параметра")
    after = {}
    for k in chosen:
        raw = (overrides or {}).get(k, p["changes"][k]["suggested"])
        after[k] = clean_value(k, raw, specs, p["mode"])
    before = {k: get_current(k) for k in after}
    journal(conn, pid, p["mode"], actor, "ACCEPTED", before, after, "принято: " + ", ".join(after))
    conn.execute("UPDATE ai_proposals SET decided_at=?,actor=? WHERE id=?", (iso_now(), str(actor), pid))
    try:
        set_many(after)
        if any(get_current(k) != v for k, v in after.items()): raise RuntimeError("значения не совпали после применения")
    except Exception as exc:
        try: set_many(before); restored = all(get_current(k) == v for k, v in before.items())
        except Exception: restored = False
        conn.execute("UPDATE ai_proposals SET status='FAILED' WHERE id=?", (pid,))
        journal(conn, pid, p["mode"], actor, "APPLY_FAILED_ROLLED_BACK" if restored else "APPLY_FAILED", before, after,
                f"ошибка: {exc}; откат {'выполнен' if restored else 'НЕ выполнен'}")
        return {"ok": False, "error": str(exc), "rolled_back": restored, "before": before, "after": after}
    conn.execute("UPDATE ai_proposals SET status='APPLIED',applied_at=? WHERE id=?", (iso_now(), pid))
    journal(conn, pid, p["mode"], actor, "APPLIED", before, after, "применено")
    return {"ok": True, "before": before, "after": after}


def rollback(conn, proposal_id, actor, get_current, set_many) -> dict:
    """Restores only the keys changed by an APPLIED proposal; other settings are untouched."""
    p = get_proposal(conn, proposal_id)
    if not p or p["status"] != "APPLIED": raise ValueError("Откат доступен только для применённого предложения")
    e = _row(conn, "SELECT before_json,after_json FROM ai_settings_history WHERE proposal_id=? AND action='APPLIED' ORDER BY id DESC LIMIT 1", (proposal_id,))
    before, after = json.loads(e["before_json"]), json.loads(e["after_json"])
    drift = [k for k in before if get_current(k) != after.get(k)]
    now_vals = {k: get_current(k) for k in before}
    set_many(before)
    conn.execute("UPDATE ai_proposals SET status='ROLLED_BACK' WHERE id=?", (proposal_id,))
    journal(conn, proposal_id, p["mode"], actor, "ROLLBACK", now_vals, before,
            "восстановлено" + (f"; значения менялись после применения: {', '.join(drift)}" if drift else ""))
    return {"ok": True, "restored": before, "drift": drift}
