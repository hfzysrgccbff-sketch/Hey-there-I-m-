"""Модули анализа Solana Gem Hunter.

Правила, общие для всех модулей:
  * нет достоверных данных -> статус UNKNOWN, никогда не «безопасно»;
  * статусы: UNKNOWN, CLEAR (флагов не найдено), WARN, RISK (+ NONE/WATCH/BREAKOUT у пробоя);
  * CLEAR означает только «в проверенных данных флагов нет» и не гарантирует безопасность или прибыль.
Сетевые вызовы получают извне (fetch, rpc), чтобы логику можно было тестировать без сети.
"""
import asyncio
import json
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

import db

GECKO = "https://api.geckoterminal.com/api/v2/networks/solana"
JUP_QUOTE = "https://lite-api.jup.ag/swap/v1/quote"
WSOL = "So11111111111111111111111111111111111111112"
ICON = {"UNKNOWN": "❔", "CLEAR": "🟡", "WARN": "🟠", "RISK": "🔴", "NONE": "⚪", "WATCH": "🟠", "BREAKOUT": "🟢"}
CLEAR_NOTE = "флагов не найдено (не гарантия)"

Fetch = Callable[..., Awaitable[Any]]
Rpc = Callable[[str, list], Awaitable[Any]]


def num(v: Any, default: float = 0.0) -> float:
    try:
        x = float(v)
        return x if x == x else default
    except (TypeError, ValueError):
        return default


def res(status: str, notes: list[str] | None = None, **data) -> dict:
    return {"status": status, "notes": notes or [], "data": data}


def unknown(why: str) -> dict:
    return res("UNKNOWN", [why])


def worst(*flags: str) -> str:
    order = ["CLEAR", "WARN", "RISK"]
    return max(flags, key=order.index) if flags else "CLEAR"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------- 1. Anti-Sniper ----------
def classify_snipers(buyers: list[tuple[str, int]], slot0: int, holders: list[dict], creator: str = "",
                     sniper_slots: int = 5) -> dict:
    """buyers: (кошелёк, slot) ранних покупок. holders: topHolders RugCheck (owner, pct)."""
    seen: dict[str, int] = {}
    for w, slot in buyers:
        if w and w != creator and w not in seen:
            seen[w] = slot
    snipers = {w for w, s in seen.items() if s - slot0 <= sniper_slots}
    held = {str(h.get("owner") or h.get("address")): num(h.get("pct")) for h in holders or []}
    early_pct = sum(held.get(w, 0.0) for w in seen)
    sniper_pct = sum(held.get(w, 0.0) for w in snipers)
    notes = [f"ранних покупателей: {len(seen)}, снайперов (первые ~2 сек.): {len(snipers)}"]
    if early_pct:
        notes.append(f"ранние покупатели в топ-холдерах держат {early_pct:.1f}%")
    status = "CLEAR"
    if len(snipers) >= 5 or sniper_pct >= 10 or early_pct >= 25:
        status = "RISK"
    elif len(snipers) >= 2 or sniper_pct >= 3 or early_pct >= 10:
        status = "WARN"
    if status == "CLEAR":
        notes.append("в окне первых сделок " + CLEAR_NOTE)
    return res(status, notes, early=sorted(seen), snipers=sorted(snipers), early_pct=round(early_pct, 1),
               sniper_pct=round(sniper_pct, 1))


async def anti_sniper(rpc: Rpc | None, report: dict, pool: str, mint: str) -> dict:
    holders = (report or {}).get("topHolders") or []
    creator = str((report or {}).get("creator") or "")
    insiders = sum(num(h.get("pct")) for h in holders if h.get("insider"))
    if not rpc or not pool:
        if insiders > 0:
            return res("WARN", [f"RugCheck помечает инсайдеров: {insiders:.1f}% supply",
                                "ранние покупатели не проверены: нужен RPC (ALCHEMY_API_KEY / SOLANA_RPC_URL)"], insiders=insiders)
        return unknown("нужен RPC (ALCHEMY_API_KEY / SOLANA_RPC_URL): без него ранние покупатели не видны")
    sigs: list[dict] = []
    before = None
    reached = False
    for _ in range(12):
        opts: dict = {"limit": 1000}
        if before:
            opts["before"] = before
        page = await rpc("getSignaturesForAddress", [pool, opts]) or []
        sigs += page
        if len(page) < 1000:
            reached = True
            break
        before = page[-1]["signature"]
    if not reached:
        # Начало истории пула недостижимо: по RugCheck оцениваем только инсайдеров, ранних покупателей не выдумываем.
        note = "у пула слишком длинная история (>12000 транзакций), ранние покупатели не определены"
        if holders:
            st = "RISK" if insiders >= 25 else "WARN" if insiders > 0 else "CLEAR"
            return res(st, [f"по топ-холдерам RugCheck инсайдеры: {insiders:.1f}% supply" if insiders else
                            "по топ-холдерам RugCheck инсайдеров не видно", note], insiders=insiders)
        return unknown(note)
    sigs = [s for s in sigs if not s.get("err")]
    if not sigs:
        return unknown("нет транзакций пула")
    sigs.sort(key=lambda s: s.get("slot", 0))
    slot0 = sigs[0]["slot"]
    buyers: list[tuple[str, int]] = []
    for s in sigs[:25]:
        tx = await rpc("getTransaction", [s["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 2}])
        keys = (((tx or {}).get("transaction") or {}).get("message") or {}).get("accountKeys") or []
        if not keys:
            continue
        signer = keys[0].get("pubkey") if isinstance(keys[0], dict) else keys[0]
        meta = (tx or {}).get("meta") or {}

        def bal(key):
            return sum(num((b.get("uiTokenAmount") or {}).get("uiAmount")) for b in meta.get(key) or []
                       if b.get("owner") == signer and b.get("mint") == mint)
        if bal("postTokenBalances") - bal("preTokenBalances") > 0:
            buyers.append((signer, s["slot"]))
    out = classify_snipers(buyers, slot0, holders, creator)
    out["notes"].append("проверены первые 25 транзакций пула; кошельки, уже вышедшие из топ-холдеров, не учтены")
    return out


# ---------- 2. Sellability ----------
def sell_assessment(report: dict, quote: dict | None, quote_err: str | None, quoted: bool) -> dict:
    notes: list[str] = []
    flags: list[str] = []
    if report:
        if report.get("rugged"):
            flags.append("RISK"); notes.append("RugCheck: токен помечен как rug")
        if report.get("freezeAuthority"):
            flags.append("RISK"); notes.append("есть freeze authority: кошельки можно заморозить")
        if report.get("mintAuthority"):
            flags.append("WARN"); notes.append("есть mint authority: можно допечатать токены")
        fee = num((report.get("transferFee") or {}).get("pct"))
        if fee >= 10:
            flags.append("RISK"); notes.append(f"налог на перевод {fee:g}%")
        elif fee > 0:
            flags.append("WARN" if fee >= 3 else "CLEAR"); notes.append(f"налог на перевод {fee:g}%")
        for r in report.get("risks") or []:
            name = str((r or {}).get("name", ""))
            if any(w in name.lower() for w in ("honeypot", "tax", "blacklist", "transfer hook")):
                flags.append("RISK" if str(r.get("level")).lower() in {"danger", "critical"} else "WARN")
                notes.append(f"RugCheck: {name}")
    if quoted:
        if quote_err == "no_route":
            flags.append("RISK"); notes.append("Jupiter не нашёл маршрут продажи")
        elif quote_err:
            notes.append("котировка продажи недоступна: " + quote_err)
        elif quote:
            impact = num(quote.get("priceImpactPct")) * 100
            if impact >= 30:
                flags.append("RISK")
            elif impact >= 10:
                flags.append("WARN")
            notes.append(f"продажа на ~$100 через Jupiter: влияние на цену {impact:.1f}%")
    else:
        notes.append("котировка продажи не запрашивалась (нет цены/decimals)")
    if "RISK" in flags or "WARN" in flags:
        status = worst(*flags)
    elif report and quoted and quote and not quote_err:
        status = "CLEAR"
        notes.append("маршрут продажи есть; контрактные ограничения котировка не проверяет")
    else:
        status = "UNKNOWN"
    return res(status, notes)


async def sellability(fetch: Fetch, report: dict, mint: str, price: float) -> dict:
    decimals = (report or {}).get("token", {}).get("decimals") if report else None
    quoted = bool(price and decimals is not None)
    quote, err = None, None
    if quoted:
        amount = int(100 / price * 10 ** int(decimals))
        try:
            quote = await fetch(JUP_QUOTE, params={"inputMint": mint, "outputMint": WSOL, "amount": str(max(1, amount)),
                                                   "slippageBps": "500"})
        except Exception as exc:
            status = getattr(exc, "status", None)
            err = "no_route" if status in (400, 404) else f"{type(exc).__name__}"
    return sell_assessment(report, quote, err, quoted)


# ---------- 3. Liquidity Monitor ----------
def liquidity_status(report: dict, liquidity: float, fdv: float) -> dict:
    if not report:
        return unknown("нет отчёта RugCheck: LP lock неизвестен")
    markets = report.get("markets") or []
    if not markets:
        return unknown("RugCheck не вернул рынки: LP lock неизвестен")
    lp = max(num(((m or {}).get("lp") or {}).get("lpLockedPct")) for m in markets)
    notes = [f"LP lock/burn {lp:.0f}%"]
    flags = []
    if lp < 20:
        flags.append("RISK"); notes.append("ликвидность почти не заблокирована")
    elif lp < 70:
        flags.append("WARN")
    if fdv and liquidity and liquidity / fdv < 0.02:
        flags.append("WARN"); notes.append("ликвидность < 2% от FDV: цена легко двигается")
    return res(worst(*flags) if flags else "CLEAR", notes, lp_locked=lp)


def liquidity_events(prev: dict | None, liq: float, lp: float | None) -> list[tuple[str, str]]:
    """prev: {"liq", "peak", "lp"} прошлого снимка. Возвращает [(тип, текст)]."""
    if not prev or not prev.get("liq") or not liq:
        return []
    out = []
    ch = (liq / prev["liq"] - 1) * 100
    if ch <= -30:
        out.append(("REMOVED", f"ликвидность упала на {abs(ch):.0f}%: ${prev['liq']:,.0f} → ${liq:,.0f}"))
    elif ch >= 50:
        out.append(("ADDED", f"ликвидность выросла на {ch:.0f}%: ${prev['liq']:,.0f} → ${liq:,.0f}"))
    peak = max(prev.get("peak", 0), prev["liq"])
    if liq <= peak * 0.5 and ch > -30:
        out.append(("DRAIN", f"ликвидность на {100 - liq / peak * 100:.0f}% ниже пика ${peak:,.0f}"))
    if lp is not None and prev.get("lp") is not None and lp <= prev["lp"] - 10:
        out.append(("LP_UNLOCK", f"доля заблокированной LP снизилась: {prev['lp']:.0f}% → {lp:.0f}%"))
    return out


# ---------- 4. Smart Money ----------
def record_smart_event(wallet: str, mint: str, delta: float, price: float, sig: str) -> None:
    with db._lock:
        db.db().execute("INSERT OR IGNORE INTO smart_events (wallet, mint, side, amount, price, sig, ts) VALUES (?,?,?,?,?,?,?)",
                        (wallet, mint, "buy" if delta > 0 else "sell", abs(delta), price or None, sig, _now()))


def wallet_performance(events: list[dict], min_closed: int = 5) -> dict:
    """FIFO-оценка реализованного PnL. Незакрытые остатки не считаются закрытыми сделками.

    Цены берутся из рыночного снимка, полученного рядом с уведомлением, а не из
    подтверждённой цены исполнения кошелька. Комиссии, MEV и проскальзывание
    не восстанавливаются из этих данных и поэтому явно исключены из результата.
    """
    by: dict[str, dict] = {}
    invalid = 0
    for index, e in enumerate(events or []):
        mint = str(e.get("mint") or "")
        side = str(e.get("side") or "").lower()
        amount, price = num(e.get("amount"), -1), num(e.get("price"), -1)
        if not mint or side not in ("buy", "sell") or amount <= 0 or price <= 0:
            invalid += 1
            continue
        p = by.setdefault(mint, {"lots": [], "buy_events": 0, "sell_events": 0,
                                 "matched_qty": 0.0, "cost": 0.0, "proceeds": 0.0,
                                 "realized_pnl": 0.0, "unmatched_sell": 0.0})
        p["buy_events" if side == "buy" else "sell_events"] += 1
        if side == "buy":
            p["lots"].append([amount, price])
            continue
        remaining = amount
        while remaining > 1e-12 and p["lots"]:
            lot = p["lots"][0]
            qty = min(remaining, lot[0])
            cost, proceeds = qty * lot[1], qty * price
            p["matched_qty"] += qty
            p["cost"] += cost
            p["proceeds"] += proceeds
            p["realized_pnl"] += proceeds - cost
            remaining -= qty
            lot[0] -= qty
            if lot[0] <= 1e-12:
                p["lots"].pop(0)
        p["unmatched_sell"] += remaining

    closed = []
    partial = []
    total_buys = total_sells = matched = cost = proceeds = pnl_usd = 0
    unmatched = 0
    for mint, p in by.items():
        total_buys += p["buy_events"]
        total_sells += p["sell_events"]
        matched += p["matched_qty"]
        cost += p["cost"]
        proceeds += p["proceeds"]
        pnl_usd += p["realized_pnl"]
        unmatched += p["unmatched_sell"]
        open_qty = sum(lot[0] for lot in p["lots"])
        if p["matched_qty"] > 0:
            pct = p["realized_pnl"] / p["cost"] * 100 if p["cost"] else 0.0
            item = {"mint": mint, "pnl_pct": pct, "pnl_usd": p["realized_pnl"],
                    "matched_qty": p["matched_qty"], "open_qty": open_qty}
            (partial if open_qty > 1e-12 else closed).append(item)
    out = {"tokens": len(by), "closed": len(closed), "partial": len(partial),
           "buys": total_buys, "sells": total_sells, "matched_qty": round(matched, 8),
           "realized_pnl_usd": round(pnl_usd, 4), "cost_basis_usd": round(cost, 4),
           "unmatched_sell_qty": round(unmatched, 8), "invalid_events": invalid,
           "open_tokens": sum(1 for p in by.values() if sum(x[0] for x in p["lots"]) > 1e-12)}
    if len(closed) < min_closed:
        return res("UNKNOWN", [f"полностью закрытых токенов {len(closed)} из {min_closed} нужных: выборка мала",
                                "FIFO по наблюдаемым рыночным снимкам, не цене исполнения; комиссии, MEV и проскальзывание не включены"], **out)
    returns = [x["pnl_pct"] for x in closed]
    wins = sum(1 for x in returns if x > 0)
    avg = sum(returns) / len(returns)
    out.update(win_rate=round(wins / len(returns) * 100, 1), avg_pnl=round(avg, 2),
               median_pnl=round(sorted(returns)[len(returns)//2], 2),
               realized_pnl_pct=round(pnl_usd / cost * 100, 2) if cost else None)
    status = "CLEAR" if avg > 0 and wins / len(returns) >= 0.5 else "WARN"
    notes = [f"win rate {out['win_rate']}%, средний PnL {avg:+.1f}% по {len(closed)} полностью закрытым токенам",
             f"расчётный реализованный PnL {pnl_usd:+.2f} USD по рыночным снимкам, не цене исполнения; комиссии, MEV и проскальзывание не включены"]
    if partial:
        notes.append(f"ещё {len(partial)} токенов имеют незакрытый остаток и не входят в win rate")
    if unmatched:
        notes.append(f"продажи без наблюдавшейся покупки: {unmatched:.6g} токенов; исключены из PnL")
    if invalid:
        notes.append(f"пропущено некорректных событий: {invalid}")
    return res(status, notes, **out)


def wallet_report(address: str, min_closed: int = 5) -> dict:
    """Отчёт по кошельку из записанных smart_events (используется /smart и рейтингом)."""
    rows = db.db().execute("SELECT mint, side, amount, price FROM smart_events WHERE wallet=? ORDER BY ts, rowid",
                           (address,)).fetchall()
    events = [{"mint": r[0], "side": r[1], "amount": r[2], "price": r[3]} for r in rows]
    return wallet_performance(events, min_closed=min_closed)


def smart_wallet_leaderboard(wallets: dict[str, str] | None = None, min_closed: int = 5,
                             limit: int = 20) -> list[dict]:
    """Рейтинг только кошельков с достаточной историей; не является рекомендацией копировать сделки."""
    if wallets is None:
        rows = db.db().execute("SELECT DISTINCT wallet FROM smart_events ORDER BY wallet").fetchall()
        wallets = {str(r[0]): str(r[0])[:8] for r in rows}
    ranked = []
    for address, name in wallets.items():
        report = wallet_report(address, min_closed=min_closed)
        data = report.get("data", {})
        if report["status"] == "UNKNOWN":
            continue
        ranked.append({"wallet": address, "name": name, "status": report["status"],
                       "closed": data.get("closed", 0), "win_rate": data.get("win_rate"),
                       "avg_pnl": data.get("avg_pnl"), "realized_pnl_usd": data.get("realized_pnl_usd"),
                       "notes": report["notes"]})
    return sorted(ranked, key=lambda x: (x["avg_pnl"] if x["avg_pnl"] is not None else -1e9,
                                         x["closed"]), reverse=True)[:max(1, min(limit, 100))]


def record_early_buyers(mint: str, early: list[str], snipers: list[str]) -> None:
    with db._lock:
        db.db().executemany("INSERT OR IGNORE INTO early_buyers (mint, wallet, sniper, seen_at) VALUES (?,?,?,?)",
                            [(mint, w, int(w in snipers), _now()) for w in early])


def record_token_hit(mint: str) -> None:
    with db._lock:
        db.db().execute("INSERT OR IGNORE INTO token_hits (mint, hit_at) VALUES (?,?)", (mint, _now()))


def smart_candidates(min_hits: int = 2) -> list[dict]:
    """Кошельки, которые рано покупали минимум min_hits токенов, дошедших до TP1 (кандидаты, не гарантия)."""
    rows = db.db().execute(
        "SELECT e.wallet, COUNT(*) hits, (SELECT COUNT(*) FROM early_buyers x WHERE x.wallet=e.wallet) seen "
        "FROM early_buyers e JOIN token_hits h ON h.mint=e.mint WHERE e.sniper=0 GROUP BY e.wallet "
        "HAVING hits>=? ORDER BY hits DESC LIMIT 15", (min_hits,))
    return [dict(r) for r in rows]


def smart_money_check(known_holders: list[str], early: list[str] | None, holders: list[str] | None = None) -> dict:
    cand = {c["wallet"]: c for c in smart_candidates()}
    found = [w for w in dict.fromkeys(list(early or []) + list(holders or [])) if w in cand]
    notes = []
    if known_holders:
        notes.append("в топ-холдерах из вашего списка: " + ", ".join(known_holders[:4]))
    if found:
        notes.append(f"среди ранних покупателей {len(found)} кошельков с прошлыми успешными входами (кандидаты, не гарантия)")
    if known_holders or found:
        return res("CLEAR", notes, wallets=found)
    if early is None:
        return res("NONE", ["ранние покупатели не определены (нет RPC или слишком длинная история пула); "
                            "известных умных кошельков среди топ-холдеров нет"])
    return res("NONE", ["известных умных кошельков среди ранних покупателей нет"])


# ---------- 5. Dev History ----------
def record_dev_token(creator: str, mint: str) -> None:
    if creator:
        with db._lock:
            db.db().execute("INSERT OR IGNORE INTO dev_tokens (creator, mint, first_seen) VALUES (?,?,?)", (creator, mint, _now()))


def set_dev_outcome(mint: str, outcome: str) -> None:
    with db._lock:
        db.db().execute("UPDATE dev_tokens SET outcome=? WHERE mint=?", (outcome, mint))


def dev_history(report: dict, mint: str) -> dict:
    creator = str((report or {}).get("creator") or "")
    if not creator:
        return unknown("создатель токена неизвестен")
    mine = [dict(r) for r in db.db().execute("SELECT mint, outcome FROM dev_tokens WHERE creator=? AND mint!=?", (creator, mint))]
    theirs = report.get("creatorTokens")
    ext = len(theirs) if isinstance(theirs, list) else None
    bad_own = [m for m in mine if m["outcome"] in ("SL", "RUG")]
    notes, flags = [], []
    supply = num(((report.get("token") or {}).get("supply")))
    bal_pct = num(report.get("creatorBalance")) / supply * 100 if supply else 0.0
    if bal_pct >= 10:
        flags.append("WARN"); notes.append(f"создатель держит {bal_pct:.1f}% supply")
    if bad_own:
        flags.append("RISK"); notes.append(f"прошлых токенов этого дева с SL/rug в нашей истории: {len(bad_own)}")
    total = max(len(mine), ext or 0)
    if total >= 5:
        flags.append("WARN"); notes.append(f"серийный запуск: {total} токенов у этого создателя")
    if total == 0 and ext is None:
        if flags:
            return res(worst(*flags), notes + ["история запусков недоступна"], creator=creator)
        return unknown("история прошлых токенов создателя недоступна")
    notes.append(f"известных прошлых токенов: {total}")
    return res(worst(*flags) if flags else "CLEAR", notes, creator=creator, prior=total)


def dev_trust(creator: str, outcomes: list[str], ext_count: int | None = None, balance_pct: float = 0.0,
              rugged_now: bool = False) -> dict:
    """Статус доверия к создателю по ЗАПИСАННОЙ истории (наша база исходов + число прошлых токенов из RugCheck).
    outcomes: исходы прошлых токенов этого дева в нашей базе (WIN/FLAT/SL/RUG/OPEN), без текущего токена.
    Статусы: TRUSTED HISTORY, NEUTRAL, SUSPICIOUS, HIGH RISK, UNKNOWN. Не гарантия: пустая история даёт UNKNOWN, а не «чисто»."""
    if not creator:
        return {"status": "UNKNOWN", "reasons": ["создатель токена неизвестен"], "stats": {}}
    bad = sum(1 for o in outcomes if o in ("SL", "RUG"))
    win = sum(1 for o in outcomes if o == "WIN")
    closed = sum(1 for o in outcomes if o in ("SL", "RUG", "WIN", "FLAT"))
    known = max(len(outcomes), ext_count or 0)
    stats = {"known_tokens": known, "tracked_outcomes": len(outcomes), "closed": closed, "wins": win, "bad": bad,
             "creator_balance_pct": round(balance_pct, 2), "external_count": ext_count}
    reasons: list[str] = []
    if rugged_now:
        return {"status": "HIGH RISK", "reasons": ["RugCheck помечает текущий токен как rugged"], "stats": stats}
    if bad >= 2 or (closed >= 2 and bad / closed >= 0.5):
        reasons.append(f"{bad} из {closed} закрытых прошлых токенов дева закончились SL или rug")
        return {"status": "HIGH RISK", "reasons": reasons, "stats": stats}
    if bad == 1:
        reasons.append("1 прошлый токен дева закончился SL или rug")
    if balance_pct >= 10:
        reasons.append(f"создатель держит {balance_pct:.1f}% supply")
    if known >= 5 and win == 0:
        reasons.append(f"серийный запуск ({known} токенов) без записанных успешных исходов")
    if reasons:
        return {"status": "SUSPICIOUS", "reasons": reasons, "stats": stats}
    if win >= 3 and bad == 0:
        return {"status": "TRUSTED HISTORY", "reasons": [f"{win} прошлых токенов дева закрыты в плюс, плохих исходов нет"], "stats": stats}
    if known == 0:
        return {"status": "UNKNOWN", "reasons": ["прошлых токенов дева в данных нет: история не проверена"], "stats": stats}
    return {"status": "NEUTRAL", "reasons": [f"известных токенов: {known}, плохих исходов нет, успешных {win}"], "stats": stats}


def simultaneous_buys(events: list[dict], window_min: float = 30.0, min_wallets: int = 2) -> list[dict]:
    """Токены, которые за окно window_min минут купили >= min_wallets разных кошельков (по smart_events).
    events: dicts с wallet, mint, side, ts (ISO). Возвращает токены по убыванию числа кошельков."""
    by: dict[str, list[tuple[float, str]]] = {}
    for e in events or []:
        if str(e.get("side")) != "buy":
            continue
        try:
            ts = datetime.fromisoformat(str(e["ts"]).replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError):
            continue
        by.setdefault(str(e.get("mint")), []).append((ts, str(e.get("wallet"))))
    out = []
    for mint, rows in by.items():
        rows.sort()
        best: set[str] = set()
        best_ts = 0.0
        for i, (t0, _w) in enumerate(rows):
            group = {w for t, w in rows[i:] if t - t0 <= window_min * 60}
            if len(group) > len(best):
                best, best_ts = group, t0
        if len(best) >= min_wallets:
            out.append({"mint": mint, "wallets": sorted(best), "count": len(best), "first_ts": best_ts})
    return sorted(out, key=lambda x: (x["count"], x["first_ts"]), reverse=True)


async def dev_history_rpc(rpc: Rpc | None, report: dict, mint: str) -> dict:
    """dev_history + активность кошелька создателя по RPC, когда списка его прошлых токенов нет нигде."""
    base = dev_history(report, mint)
    creator = str((report or {}).get("creator") or "")
    if base["status"] != "UNKNOWN" or not rpc or not creator:
        return base
    sigs = await rpc("getSignaturesForAddress", [creator, {"limit": 1000}]) or []
    n = len(sigs)
    if not n:
        return res("WARN", ["у кошелька создателя нет транзакций в RPC: возможно, свежий кошелёк"], creator=creator)
    oldest = min((num(s.get("blockTime")) for s in sigs if s.get("blockTime")), default=0)
    age_days = (datetime.now(timezone.utc).timestamp() - oldest) / 86400 if oldest else None
    if n < 1000 and age_days is not None and age_days < 1:
        return res("WARN", [f"свежий кошелёк создателя: {n} транзакций, возраст {age_days * 24:.0f} ч",
                            "список прошлых токенов недоступен"], creator=creator)
    desc = f"{n}+" if n >= 1000 else str(n)
    age = f", возраст ≥ {age_days:.0f} дн." if age_days is not None and n < 1000 else ""
    return res("NONE", [f"список прошлых токенов недоступен; кошелёк создателя: {desc} транзакций{age}"], creator=creator)


# ---------- 6. Volume Manipulation ----------
def volume_manipulation(trades: list[dict], min_trades: int = 30) -> dict:
    rows = []
    for t in trades or []:
        a = t.get("attributes") or t
        vol = num(a.get("volume_in_usd"))
        if vol > 0 and a.get("tx_from_address") and a.get("kind") in ("buy", "sell"):
            rows.append((a["tx_from_address"], a["kind"], vol))
    if len(rows) < min_trades:
        return unknown(f"мало сделок для анализа ({len(rows)} из {min_trades})")
    total = sum(v for _, _, v in rows)
    per: dict[str, dict] = {}
    for w, k, v in rows:
        d = per.setdefault(w, {"buy": 0.0, "sell": 0.0})
        d[k] += v
    wash = sum(2 * min(d["buy"], d["sell"]) for d in per.values()) / total
    top3 = sum(sorted((d["buy"] + d["sell"] for d in per.values()), reverse=True)[:3]) / total
    uniq = len(per) / len(rows)
    sizes = Counter(round(v, 0) for _, _, v in rows)
    same = sizes.most_common(1)[0][1] / len(rows)
    notes = [f"кошельков {len(per)} на {len(rows)} сделок; оборот в обе стороны одним кошельком {wash * 100:.0f}%; топ-3 кошелька {top3 * 100:.0f}% объёма"]
    flags = []
    if wash >= 0.4:
        flags.append("RISK")
    elif wash >= 0.2:
        flags.append("WARN")
    if top3 >= 0.6:
        flags.append("WARN")
    if uniq < 0.15 or same >= 0.4:
        flags.append("WARN"); notes.append("повторяющиеся суммы или мало уникальных кошельков")
    if not flags:
        notes.append("по последним сделкам " + CLEAR_NOTE)
    notes.append("адрес в данных — подписант транзакции, боты и роутеры могут искажать картину")
    return res(worst(*flags) if flags else "CLEAR", notes, wash=round(wash, 2), top3=round(top3, 2))


async def rpc_trades(rpc: Rpc, pool: str, mint: str, price: float, n: int = 40) -> list[dict]:
    """Последние сделки пула из RPC (когда GeckoTerminal недоступен): подписант, сторона по изменению токена, объём в USD."""
    sigs = [x for x in (await rpc("getSignaturesForAddress", [pool, {"limit": n}]) or []) if not x.get("err")]
    txs = await asyncio.gather(*[rpc("getTransaction", [x["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 2}])
                                 for x in sigs], return_exceptions=True)
    out = []
    for tx in txs:
        if isinstance(tx, BaseException) or not tx:
            continue
        keys = (((tx.get("transaction") or {}).get("message") or {}).get("accountKeys")) or []
        if not keys:
            continue
        signer = keys[0].get("pubkey") if isinstance(keys[0], dict) else keys[0]
        meta = tx.get("meta") or {}

        def bal(key):
            return sum(num((b.get("uiTokenAmount") or {}).get("uiAmount")) for b in meta.get(key) or []
                       if b.get("owner") == signer and b.get("mint") == mint)
        d = bal("postTokenBalances") - bal("preTokenBalances")
        if d and price:
            out.append({"tx_from_address": signer, "kind": "buy" if d > 0 else "sell", "volume_in_usd": abs(d) * price})
    return out


async def volume_check(fetch: Fetch, pool: str, rpc: Rpc | None = None, mint: str = "", price: float = 0.0) -> dict:
    if not pool:
        return unknown("адрес пула неизвестен")
    err = None
    for attempt in range(2):
        try:
            data = await fetch(f"{GECKO}/pools/{pool}/trades")
            return volume_manipulation((data or {}).get("data") or [])
        except Exception as exc:
            err = exc
            if type(exc).__name__ == "GeckoCooldown" or attempt:
                break
            await asyncio.sleep(1.5)
    if rpc and mint and price:  # запасной источник: сделки пула напрямую из блокчейна
        out = volume_manipulation(await rpc_trades(rpc, pool, mint, price), min_trades=20)
        out["notes"].insert(0, "данные из RPC (GeckoTerminal ограничил запросы)")
        return out
    return unknown(f"GeckoTerminal недоступен ({type(err).__name__}), запасного источника нет")


# ---------- 7. Breakout ----------
def breakout(candles: list[list], attrs: dict | None) -> dict:
    """candles: OHLCV GeckoTerminal, новые первыми: [ts, o, h, l, c, v]. У совсем новых токенов свечей мало:
    тогда по свечам судим только если их хватает, остальное оцениваем по транзакциям из attrs."""
    candles = candles or []
    tx = (attrs or {}).get("transactions") or {}
    enough = len(candles) >= 5
    ratio, broke, hits, notes = 0.0, False, 0, []
    if not enough and not tx:
        return unknown(f"мало свечей для анализа ({len(candles)}) и нет данных о транзакциях")
    if enough:
        k = max(2, len(candles) // 4)
        recent, base = candles[:k], candles[k:12 + k]
        base_vol = sum(num(c[5]) for c in base) / len(base) * k
        ratio = sum(num(c[5]) for c in recent) / base_vol if base_vol else 0.0
        high = max(num(c[2]) for c in base)
        close = num(candles[0][4])
        broke = bool(high) and close > high
    else:
        notes.append(f"свечей мало ({len(candles)}): оценка по транзакциям за 5 мин / час")
    if ratio >= 2:
        hits += 1; notes.append(f"объём x{ratio:.1f} к среднему")
    if broke:
        hits += 1; notes.append("цена выше максимума предыдущих свечей")
    b5, b1h = num((tx.get("m5") or {}).get("buyers")), num((tx.get("h1") or {}).get("buyers"))
    if b1h and b5 >= b1h / 12 * 1.5 and b5 >= 5:
        hits += 1; notes.append(f"покупателей за 5 мин {b5:.0f} (в среднем {b1h / 12:.0f})")
    m5 = tx.get("m5") or {}
    if num(m5.get("buys")) >= 1.5 * max(1, num(m5.get("sells"))):
        hits += 1; notes.append("покупок вдвое больше продаж")
    status = "BREAKOUT" if hits >= 3 else "WATCH" if hits == 2 else "NONE"
    if status == "NONE":
        notes = ["признаков пробоя нет"] + ([] if enough else ["(свечей мало, оценка по транзакциям)"])
    return res(status, notes, hits=hits, volume_ratio=round(ratio, 1))


async def breakout_check(fetch: Fetch, pool: str, attrs: dict | None = None) -> dict:
    if not pool:
        return unknown("адрес пула неизвестен")
    data = await fetch(f"{GECKO}/pools/{pool}/ohlcv/minute", params={"aggregate": "5", "limit": "13"})
    candles = (((data or {}).get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
    if len(candles) < 8:  # новый токен: берём минутные свечи
        data = await fetch(f"{GECKO}/pools/{pool}/ohlcv/minute", params={"aggregate": "1", "limit": "30"})
        c1 = (((data or {}).get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
        if len(c1) > len(candles):
            candles = c1
    return breakout(candles, attrs)


# ---------- 8. Token Migration ----------
def migration_events(mint: str, pairs: list[dict], min_liq: float = 1000) -> list[dict]:
    """Сравнивает пары токена с известными в базе. Каждый новый пул уведомляется один раз.

    Первое наблюдение токена — базовая линия без алертов."""
    c = db.db()
    known = {r["pair"]: dict(r) for r in c.execute("SELECT * FROM migrations WHERE mint=?", (mint,))}
    first_time = not known
    out = []
    best_old = max(known.values(), key=lambda r: r["liquidity"], default=None)
    for p in pairs:
        addr = p.get("pairAddress")
        if not addr or addr in known:
            continue
        liq = num((p.get("liquidity") or {}).get("usd"))
        dex = str(p.get("dexId") or "")
        with db._lock:
            cur = c.execute("INSERT OR IGNORE INTO migrations (mint, pair, dex, liquidity, first_seen, alerted) VALUES (?,?,?,?,?,?)",
                            (mint, addr, dex, liq, _now(), 0 if not first_time and liq >= min_liq else 1))
        if cur.rowcount and not first_time and liq >= min_liq:
            out.append({"mint": mint, "pair": addr, "to": dex, "liquidity": liq, "url": p.get("url"),
                        "from": best_old["dex"] if best_old else "?", "from_liq": best_old["liquidity"] if best_old else 0})
            with db._lock:
                c.execute("UPDATE migrations SET alerted=1 WHERE mint=? AND pair=?", (mint, addr))
    return out


def migration_baseline(mint: str, pairs: list[dict]) -> None:
    """Записывает текущие пары без алертов (вызывается при сигнале)."""
    if not db.db().execute("SELECT 1 FROM migrations WHERE mint=? LIMIT 1", (mint,)).fetchone():
        migration_events(mint, pairs)


def already_signaled(mint: str) -> bool:
    return db.db().execute("SELECT 1 FROM trades WHERE mint=? LIMIT 1", (mint,)).fetchone() is not None


# ---------- сводка ----------
MODULES = [("sniper", "Anti-Sniper"), ("sell", "Sellability"), ("liquidity", "Liquidity"), ("smart", "Smart Money"),
           ("dev", "Dev History"), ("volume", "Volume"), ("breakout", "Breakout"), ("dup", "Duplicates"),
           ("dq", "Data Quality"), ("unified", "Unified Score")]


async def safe(coro) -> dict:
    try:
        return await coro
    except Exception as exc:
        return unknown(f"ошибка источника данных ({type(exc).__name__})")


def format_analysis(a: dict | None, verbose: bool = False) -> str:
    if not a:
        return ""
    lines = []
    for key, title in MODULES:
        r = a.get(key)
        if not r:
            continue
        line = f"{ICON.get(r['status'], '❔')} {title}: <b>{r['status']}</b>"
        if key == "unified" and r.get("data", {}).get("score") is not None:
            line += f" {r['data']['score']}/100"
        if verbose and r["notes"]:
            line += " — " + "; ".join(r["notes"])
        elif r["notes"] and r["status"] in ("WARN", "RISK", "UNKNOWN", "BREAKOUT", "DEGRADED", "DOWN", "LOW", "MEDIUM", "HIGH"):
            line += " — " + r["notes"][0]
        lines.append(line)
    extra = a.get("anti_rug2")
    if extra:
        line = f"🛡 Anti-Rug 2.0: <b>{extra.get('status', 'UNKNOWN')}</b>"
        if extra.get("score") is not None:
            line += f" · Risk Score {extra['score']}/100 · покрытие {extra.get('coverage', 0)}%"
        if extra.get("notes"):
            line += " — " + "; ".join(extra["notes"][:3])
        lines.append(line)
    gem = a.get("gem_score")
    if gem:
        line = f"💎 AI Gem Score: <b>{gem.get('score', 'UNKNOWN')}/100</b> · уверенность {gem.get('confidence', 0)}%"
        lines.append(line)
    return "\n".join(lines)


async def analyze(fetch: Fetch, rpc: Rpc | None, *, mint: str, pool: str, report: dict, price: float,
                  liquidity: float, fdv: float, attrs: dict | None, known_holders: list[str]) -> dict:
    sniper, sell, vol, brk = await asyncio.gather(
        safe(anti_sniper(rpc, report, pool, mint)), safe(sellability(fetch, report, mint, price)),
        safe(volume_check(fetch, pool, rpc, mint, price)), safe(breakout_check(fetch, pool, attrs)))
    early = (sniper.get("data") or {}).get("early")  # None, если ранних покупателей определить не удалось
    try:
        top = [str(h.get("owner") or h.get("address")) for h in (report or {}).get("topHolders") or []]
        smart = smart_money_check(known_holders, early, top)
        dev = await safe(dev_history_rpc(rpc, report, mint))
    except Exception as exc:
        smart = dev = unknown(f"ошибка ({type(exc).__name__})")
    if early:
        record_early_buyers(mint, early, sniper["data"].get("snipers", []))
    return {"sniper": sniper, "sell": sell, "liquidity": liquidity_status(report, liquidity, fdv), "smart": smart,
            "dev": dev, "volume": vol, "breakout": brk}
