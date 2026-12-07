"""Advanced Alerts: правила из нескольких условий (AND / OR) по реальным метрикам токена.

Неизвестное значение (None) никогда не выполняет условие: «нет данных» не считается совпадением.
Защита от дублей: пауза на пару (правило, токен) и потолок срабатываний правила в час.
"""
import json
import time
from typing import Any, Optional

# ключ -> (подпись, тип, источник данных)
FIELDS = {
    "fdv_usd": ("FDV / Market Cap, $", "num", "scan_feed (DexScreener/GeckoTerminal)"),
    "liquidity": ("Ликвидность, $", "num", "scan_feed"),
    "volume_5m": ("Объём за 5 мин, $", "num", "scan_feed"),
    "buys_5m": ("Покупки за 5 мин", "num", "scan_feed"),
    "sells_5m": ("Продажи за 5 мин", "num", "scan_feed"),
    "buy_sell_ratio": ("Buy/Sell ratio (5 мин)", "num", "scan_feed"),
    "age_minutes": ("Возраст токена, мин", "num", "scan_feed"),
    "gem_score": ("Gem Score (0-100)", "num", "анализ отслеживаемых токенов"),
    "anti_rug_status": ("Anti-Rug / RugCheck статус", "enum:CLEAR,WARN,RISK,UNKNOWN", "анализ отслеживаемых токенов"),
    "smart_wallets_30m": ("Кошельков Smart Money купили за 30 мин", "num", "smart_events (твои кошельки)"),
    "x_mentions_24h": ("Упоминаний токена в X за 24 ч (по контракту)", "num", "x_posts (твоя история)"),
    "x_bullish_24h": ("BULLISH постов о токене в X за 24 ч", "num", "x_posts (твоя история)"),
    "x_bearish_24h": ("BEARISH постов о токене в X за 24 ч", "num", "x_posts (твоя история)"),
}
OPS = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
       "==": lambda a, b: a == b, "!=": lambda a, b: a != b}
MAX_CONDITIONS = 8
MAX_RULES_PER_USER = 20

TEMPLATES = [
    {"key": "liq_runner", "name": "Ранний раннер", "logic": "AND", "cooldown_min": 60,
     "conditions": [{"field": "liquidity", "op": ">=", "value": 15000}, {"field": "buy_sell_ratio", "op": ">=", "value": 1.5},
                    {"field": "age_minutes", "op": "<=", "value": 120}]},
    {"key": "smart_in", "name": "Smart Money зашёл", "logic": "AND", "cooldown_min": 120,
     "conditions": [{"field": "smart_wallets_30m", "op": ">=", "value": 2}, {"field": "anti_rug_status", "op": "!=", "value": "RISK"}]},
    {"key": "social_buzz", "name": "Шум в X + объём", "logic": "AND", "cooldown_min": 120,
     "conditions": [{"field": "x_mentions_24h", "op": ">=", "value": 2}, {"field": "volume_5m", "op": ">=", "value": 5000}]},
    {"key": "safe_gem", "name": "Чистый gem", "logic": "AND", "cooldown_min": 180,
     "conditions": [{"field": "gem_score", "op": ">=", "value": 70}, {"field": "anti_rug_status", "op": "==", "value": "CLEAR"}]},
]


def _num(v: Any) -> float:
    if isinstance(v, bool):
        raise ValueError("число ожидалось, получено логическое значение")
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError("значение должно быть числом")
    if f != f or f in (float("inf"), float("-inf")):
        raise ValueError("значение должно быть конечным числом")
    return f


def validate_condition(c: Any) -> dict:
    if not isinstance(c, dict):
        raise ValueError("некорректное условие")
    field, op = str(c.get("field", "")), str(c.get("op", ""))
    if field not in FIELDS:
        raise ValueError(f"неизвестный параметр: {field[:30]}")
    if op not in OPS:
        raise ValueError("неизвестный оператор сравнения")
    typ = FIELDS[field][1]
    if typ.startswith("enum:"):
        allowed = typ[5:].split(",")
        val = str(c.get("value", "")).upper()
        if val not in allowed:
            raise ValueError(f"для {FIELDS[field][0]} допустимо: {', '.join(allowed)}")
        if op not in ("==", "!="):
            raise ValueError("для статуса доступны только == и !=")
        return {"field": field, "op": op, "value": val}
    val = _num(c.get("value"))
    if val < 0 and field != "buy_sell_ratio":
        raise ValueError("значение не может быть отрицательным")
    if val > 1e13:
        raise ValueError("слишком большое значение")
    return {"field": field, "op": op, "value": val}


def validate_rule(body: dict) -> dict:
    name = str(body.get("name", "")).strip()
    if not 1 <= len(name) <= 60:
        raise ValueError("Название правила: от 1 до 60 символов")
    logic = str(body.get("logic", "AND")).upper()
    if logic not in ("AND", "OR"):
        raise ValueError("Логика должна быть AND или OR")
    conds = body.get("conditions")
    if not isinstance(conds, list) or not 1 <= len(conds) <= MAX_CONDITIONS:
        raise ValueError(f"Нужно от 1 до {MAX_CONDITIONS} условий")
    try:
        cooldown = int(body.get("cooldown_min", 60))
        per_hour = int(body.get("max_per_hour", 6))
    except (TypeError, ValueError):
        raise ValueError("Частота уведомлений должна быть числом")
    if not 5 <= cooldown <= 1440:
        raise ValueError("Пауза для одного токена: от 5 до 1440 минут")
    if not 1 <= per_hour <= 60:
        raise ValueError("Максимум срабатываний в час: от 1 до 60")
    return {"name": name, "logic": logic, "conditions": [validate_condition(c) for c in conds], "cooldown_min": cooldown,
            "max_per_hour": per_hour, "telegram": bool(body.get("telegram", True)), "enabled": bool(body.get("enabled", True))}


def evaluate(rule: dict, ctx: dict) -> tuple[bool, list[str]]:
    """Возвращает (сработало, причины). None в ctx — условие не выполнено."""
    hits, results = [], []
    for c in rule["conditions"]:
        v = ctx.get(c["field"])
        ok = False
        if v is not None:
            try:
                ok = bool(OPS[c["op"]](v, c["value"]))
            except TypeError:
                ok = False
        results.append(ok)
        if ok:
            hits.append(f"{FIELDS[c['field']][0]} {c['op']} {c['value']:g}" if isinstance(c["value"], float)
                        else f"{FIELDS[c['field']][0]} {c['op']} {c['value']}")
    matched = all(results) if rule["logic"] == "AND" else any(results)
    return matched, hits if matched else []


def can_fire(con, rule: dict, mint: str, now: Optional[float] = None) -> tuple[bool, str]:
    """Дедупликация: пауза на (правило, токен) и потолок срабатываний в час."""
    now = now or time.time()
    last = con.execute("SELECT MAX(ts) FROM alert_rule_events WHERE rule_id=? AND mint=?", (rule["id"], mint)).fetchone()[0]
    if last and now - last < rule["cooldown_min"] * 60:
        return False, "cooldown"
    n = con.execute("SELECT COUNT(*) FROM alert_rule_events WHERE rule_id=? AND ts>?", (rule["id"], now - 3600)).fetchone()[0]
    if n >= rule["max_per_hour"]:
        return False, "hourly_cap"
    return True, ""


def record_event(con, rule: dict, mint: str, symbol: str, reasons: list[str], snapshot: dict, now: Optional[float] = None) -> int:
    cur = con.execute("INSERT INTO alert_rule_events (rule_id, uid, mint, symbol, ts, reasons, snapshot) VALUES (?,?,?,?,?,?,?)",
                      (rule["id"], rule["uid"], mint, symbol, now or time.time(), json.dumps(reasons, ensure_ascii=False),
                       json.dumps(snapshot, ensure_ascii=False, default=str)))
    return cur.lastrowid


def row_to_rule(r) -> dict:
    d = dict(r)
    d["conditions"] = json.loads(d["conditions"])
    for k in ("telegram", "enabled"):
        d[k] = bool(d[k])
    return d


def format_message(rule: dict, symbol: str, mint: str, reasons: list[str], ctx: dict) -> str:
    def f(v):
        return "—" if v is None else (f"{v:,.0f}" if isinstance(v, (int, float)) and abs(v) >= 100 else str(v))
    return (f"🔔 <b>{_esc(rule['name'])}</b> ({rule['logic']})\n<b>${_esc(symbol or '?')}</b> <code>{mint}</code>\n"
            + "\n".join("• " + _esc(r) for r in reasons)
            + f"\nЛиквидность ${f(ctx.get('liquidity'))} · FDV ${f(ctx.get('fdv_usd'))} · объём 5м ${f(ctx.get('volume_5m'))}\n"
              "Не рекомендация: проверь токен в приложении.")


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
