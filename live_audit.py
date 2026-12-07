"""Live Trading audit: read-only. Checks the current configuration and lists known code gaps.

Never enables anything, never touches keys (only reports whether they exist). Status:
OK / WARN / FAIL / INFO. Unknown values are WARN, never OK.
"""
from __future__ import annotations
from typing import Any

# Gaps found by reading the code (see test_live_audit: the tests inspect the source and fail once
# a gap is closed, so this list must be updated together with the fix).
KNOWN_GAPS = [
    ("GAP_QTY0_FALLBACK", "qty0 открытой Live-позиции берётся из подтверждённой транзакции; если факт не удалось прочитать, "
                          "остаётся квота (позиция помечена qty0_source=quote). Продажа ограничена реальным балансом кошелька."),
]


def _row(i: str, status: str, text: str) -> dict:
    return {"id": i, "status": status, "text": text}


def audit(s: dict[str, Any]) -> dict:
    rows: list[dict] = []
    g = s.get
    rows.append(_row("ALLOWED", "OK" if not g("allowed") else "INFO",
                     "LIVE_TRADING_ALLOWED=false: реальные сделки невозможны" if not g("allowed")
                     else "LIVE_TRADING_ALLOWED=true: допуск к реальным сделкам открыт на уровне деплоя"))
    if g("enabled") and not g("allowed"):
        rows.append(_row("ENABLED_BLOCKED", "FAIL", "Live включён в настройках при закрытом допуске: несогласованное состояние"))
    rows.append(_row("ENABLED", "INFO", "Live включён" if g("enabled") else "Live выключен"))
    key = g("key_configured")
    rows.append(_row("KEY", "INFO", "ключ кошелька задан" if key else "ключ кошелька не задан"))
    if g("key_in_env") and g("key_in_panel"):
        rows.append(_row("KEY_SOURCES", "WARN", "ключ задан и в переменной, и в панели: проверь, какой используется"))
    if g("key_in_panel"):
        rows.append(_row("KEY_ENC", "OK" if g("encryption_key_set") else "FAIL",
                         "ключ из панели хранится зашифрованным (Fernet)" if g("encryption_key_set")
                         else "ключ из панели без SOLANA_KEY_ENCRYPTION_KEY: расшифровать нельзя"))
    elif g("encryption_key_set") is False:
        rows.append(_row("KEY_ENC", "WARN", "SOLANA_KEY_ENCRYPTION_KEY не задан: ключ в панели сохранить не получится"))
    rows.append(_row("RPC", "OK" if g("rpc_set") else ("WARN" if g("allowed") else "INFO"),
                     "RPC задан" if g("rpc_set") else "RPC не задан: Live не сможет работать"))
    rows.append(_row("OWNER", "OK" if g("owner_set") else "FAIL",
                     "владелец определён (OWNER_CHAT_ID)" if g("owner_set") else "OWNER_CHAT_ID не задан: Live-уведомления и проверка владельца не работают"))
    rows.append(_row("RUGCHECK", "OK" if g("rugcheck_required") else "WARN",
                     "RugCheck обязателен для сканера" if g("rugcheck_required") else "RugCheck необязателен для сканера (Live-guard всё равно требует свежий отчёт)"))
    lp = g("min_lp_locked_pct")
    rows.append(_row("LP_LOCK", "OK" if lp is not None and lp >= 50 else "WARN",
                     f"Live покупает только при LP залочена/сожжена ≥ {lp:g}%" if lp is not None else "порог LP неизвестен"))
    buy, daily, mx = g("buy_sol"), g("daily_limit_sol"), g("max_open")
    if None not in (buy, daily, mx):
        worst = buy * mx
        rows.append(_row("EXPOSURE", "OK" if worst <= daily * 3 else "WARN",
                         f"размер покупки {buy:g} SOL, позиций до {mx}, дневной лимит {daily:g} SOL "
                         f"(одновременно в риске до {worst:g} SOL)"))
        rows.append(_row("DAILY", "OK" if daily <= 1.0 else "WARN", f"дневной лимит {daily:g} SOL"))
    sl = g("slippage_pct")
    if sl is not None:
        rows.append(_row("SLIPPAGE", "OK" if sl <= 15 else "WARN",
                         f"допустимое проскальзывание {sl:g}%" + ("" if sl <= 15 else " — высокое, при низкой ликвидности сильно ухудшает цену")))
    imp = g("max_impact_pct")
    rows.append(_row("IMPACT", "OK" if imp and imp <= 15 else "WARN",
                     f"покупка отклоняется при ценовом влиянии выше {imp:g}%" if imp else "лимит ценового влияния для Live-покупок не задан"))
    if g("kill_switch"):
        rows.append(_row("KILL", "INFO", "аварийная остановка включена: Live-покупки блокируются"))
    pend = g("pending_confirmation", 0)
    rows.append(_row("PENDING", "WARN" if pend else "OK",
                     f"{pend} покупок с неизвестным статусом: сверь вручную в Solscan" if pend else "нет покупок с неизвестным статусом"))
    rows.append(_row("BACKUP", "OK" if g("backup_ok") else "WARN",
                     "резервная копия БД есть" if g("backup_ok") else "резервная копия БД не найдена"))
    for gid, text in KNOWN_GAPS:
        rows.append(_row(gid, "WARN", text))
    counts = {k: sum(1 for r in rows if r["status"] == k) for k in ("FAIL", "WARN", "OK", "INFO")}
    overall = "FAIL" if counts["FAIL"] else "WARN" if counts["WARN"] else "OK"
    return {"overall": overall, "counts": counts, "rows": rows,
            "note": "Это проверка конфигурации и известных пробелов кода, не гарантия безопасности. Ничего не включалось и не менялось."}
