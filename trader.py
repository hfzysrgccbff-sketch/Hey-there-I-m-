"""Live Trading: реальные свопы через Jupiter с ключом из SOLANA_PRIVATE_KEY.

Выключено по умолчанию. Включает только владелец командой /live on. Это реальные деньги: свопы мем-токенов
могут не пройти, исполниться по худшей цене (MEV, проскальзывание) или оказаться honeypot. Не гарантия прибыли.
"""
import asyncio
import base64
import json
import os
from typing import Any, Awaitable, Callable

import aiohttp

JUP_BASE = os.getenv("JUPITER_API_URL", "https://lite-api.jup.ag/swap/v1").rstrip("/")
SOL_MINT = "So11111111111111111111111111111111111111112"
LAMPORTS = 1_000_000_000
FEE_RESERVE_SOL = 0.01  # не тратим на покупки: нужно на комиссии и rent

_KEYPAIR: Any = None
_KEY_ERROR = ""


KEY_SOURCE = ""  # "env" | "panel" | ""


def _parse(raw: str):
    from solders.keypair import Keypair
    if raw.startswith("["):
        return Keypair.from_bytes(bytes(json.loads(raw)))
    return Keypair.from_base58_string(raw)


def set_key(raw: str, source: str) -> None:
    """Устанавливает ключ; бросает ValueError без текста ключа."""
    global _KEYPAIR, _KEY_ERROR, KEY_SOURCE
    raw = (raw or "").strip()
    if not raw:
        _KEYPAIR, KEY_SOURCE, _KEY_ERROR = None, "", "ключ не задан"
        return
    try:
        _KEYPAIR = _parse(raw)
        KEY_SOURCE, _KEY_ERROR = source, ""
    except Exception as e:  # ключ не логируем и не включаем в текст ошибки; прежний ключ остаётся
        msg = f"ключ не распознан ({type(e).__name__}); нужен base58 или JSON-массив байт"
        if _KEYPAIR is None:
            _KEY_ERROR = msg
        raise ValueError(msg)


def load_keypair(panel_key: str = "") -> None:
    """Ключ из панели (kv) приоритетнее переменной SOLANA_PRIVATE_KEY."""
    global _KEY_ERROR
    for raw, src in ((panel_key, "panel"), (os.getenv("SOLANA_PRIVATE_KEY", ""), "env")):
        if raw and raw.strip():
            try:
                set_key(raw, src)
                return
            except ValueError:
                continue
    if not _KEY_ERROR:
        _KEY_ERROR = "SOLANA_PRIVATE_KEY не задан"


load_keypair()


def configured() -> bool:
    return _KEYPAIR is not None


def key_error() -> str:
    return _KEY_ERROR


def address() -> str:
    return str(_KEYPAIR.pubkey()) if _KEYPAIR else ""


Rpc = Callable[[str, list], Awaitable[Any]]


async def sol_balance(rpc: Rpc) -> float:
    res = await rpc("getBalance", [address(), {"commitment": "confirmed"}])
    return (res or {}).get("value", 0) / LAMPORTS


async def token_balance_raw(rpc: Rpc, mint: str) -> int:
    res = await rpc("getTokenAccountsByOwner", [address(), {"mint": mint}, {"encoding": "jsonParsed", "commitment": "confirmed"}])
    total = 0
    for acc in (res or {}).get("value", []):
        info = acc["account"]["data"]["parsed"]["info"]["tokenAmount"]
        total += int(info["amount"])
    return total


async def _quote(http: aiohttp.ClientSession, inp: str, out: str, amount: int, slippage_bps: int) -> dict:
    params = {"inputMint": inp, "outputMint": out, "amount": str(amount), "slippageBps": str(slippage_bps)}
    async with http.get(f"{JUP_BASE}/quote", params=params) as r:
        data = await r.json(content_type=None)
        if r.status != 200 or "outAmount" not in data:
            raise RuntimeError(f"Jupiter quote: {str(data)[:200]}")
        return data


async def _send(http: aiohttp.ClientSession, rpc: Rpc, quote: dict, priority_lamports: int) -> str:
    from solders.transaction import VersionedTransaction
    body = {"quoteResponse": quote, "userPublicKey": address(), "dynamicComputeUnitLimit": True,
            "prioritizationFeeLamports": priority_lamports}
    async with http.post(f"{JUP_BASE}/swap", json=body) as r:
        data = await r.json(content_type=None)
        if r.status != 200 or "swapTransaction" not in data:
            raise RuntimeError(f"Jupiter swap: {str(data)[:200]}")
    unsigned = VersionedTransaction.from_bytes(base64.b64decode(data["swapTransaction"]))
    signed = VersionedTransaction(unsigned.message, [_KEYPAIR])
    sig = await rpc("sendTransaction", [base64.b64encode(bytes(signed)).decode(),
                                        {"encoding": "base64", "skipPreflight": False, "maxRetries": 3}])
    for _ in range(40):  # ~60 c
        await asyncio.sleep(1.5)
        st = ((await rpc("getSignatureStatuses", [[sig], {"searchTransactionHistory": True}])) or {}).get("value", [None])[0]
        if st:
            if st.get("err"):
                raise RuntimeError(f"Транзакция отклонена сетью: {st['err']}")
            if st.get("confirmationStatus") in ("confirmed", "finalized"):
                return sig
    raise RuntimeError(f"Нет подтверждения за 60 с, проверь вручную: {sig}")


async def buy(http: aiohttp.ClientSession, rpc: Rpc, mint: str, sol: float, slippage_bps: int, priority_lamports: int,
              max_impact_pct: float | None = None) -> dict:
    """Покупка токена за SOL. Возвращает {sig, spent_sol, out_raw}.

    max_impact_pct: если задан, покупка отклоняется до отправки, когда ценовое влияние квоты выше лимита
    или неизвестно (fail-closed). На продажи лимит не действует: выход из позиции не должен блокироваться."""
    q = await _quote(http, SOL_MINT, mint, int(sol * LAMPORTS), slippage_bps)
    if max_impact_pct is not None:
        imp = _impact(q)
        if imp is None:
            raise RuntimeError("Jupiter не вернул ценовое влияние квоты: покупка отклонена (нет данных)")
        if imp > max_impact_pct:
            raise RuntimeError(f"Ценовое влияние {imp:.2f}% выше лимита {max_impact_pct:g}%: покупка отклонена")
    sig = await _send(http, rpc, q, priority_lamports)
    return {"sig": sig, "spent_sol": sol, "out_raw": int(q["outAmount"]),
            "quote": {"quoted": float(q["outAmount"]), "impact_pct": _impact(q), "slippage_bps": slippage_bps}}


async def sell(http: aiohttp.ClientSession, rpc: Rpc, mint: str, amount_raw: int, slippage_bps: int, priority_lamports: int) -> dict:
    """Продажа amount_raw токена за SOL. Возвращает {sig, got_sol}."""
    q = await _quote(http, mint, SOL_MINT, amount_raw, slippage_bps)
    sig = await _send(http, rpc, q, priority_lamports)
    return {"sig": sig, "got_sol": int(q["outAmount"]) / LAMPORTS,
            "quote": {"quoted": int(q["outAmount"]) / LAMPORTS, "impact_pct": _impact(q), "slippage_bps": slippage_bps}}


async def sellability(http: aiohttp.ClientSession, mint: str, sol: float, slippage_bps: int,
                      max_impact_pct: float = 10.0, max_roundtrip_loss_pct: float = 35.0) -> dict:
    """Проверка продажи ДО покупки по котировкам Jupiter (транзакции не отправляются и не симулируются):
    1) есть ли маршрут SOL -> токен и токен -> SOL, 2) ценовое влияние продажи, 3) потеря на круге «купил и сразу продал».
    Fail-closed: нет маршрута или нет данных -> ok=False. Не доказывает, что токен не honeypot: транзакционная симуляция
    продажи невозможна, пока токена нет в кошельке."""
    out: dict = {"ok": False, "status": "UNKNOWN", "notes": [], "buy_impact_pct": None, "sell_impact_pct": None,
                 "roundtrip_loss_pct": None, "route": False}
    try:
        qb = await _quote(http, SOL_MINT, mint, int(sol * LAMPORTS), slippage_bps)
    except Exception as exc:
        out["status"] = "RISK"
        out["notes"].append("Нет маршрута покупки в Jupiter: " + str(exc)[:120])
        return out
    out["buy_impact_pct"] = _impact(qb)
    try:
        qs = await _quote(http, mint, SOL_MINT, int(qb["outAmount"]), slippage_bps)
    except Exception as exc:
        out["status"] = "RISK"
        out["notes"].append("Нет маршрута ПРОДАЖИ в Jupiter: " + str(exc)[:120])
        return out
    out["route"] = True
    out["sell_impact_pct"] = _impact(qs)
    back = int(qs["outAmount"]) / LAMPORTS
    out["roundtrip_loss_pct"] = round((1 - back / sol) * 100, 2) if sol > 0 else None
    bad = []
    if out["sell_impact_pct"] is None:
        out["notes"].append("Jupiter не вернул ценовое влияние продажи: данных нет")
    elif out["sell_impact_pct"] > max_impact_pct:
        bad.append(f"ценовое влияние продажи {out['sell_impact_pct']:.2f}% выше лимита {max_impact_pct:g}%")
    if out["roundtrip_loss_pct"] is not None and out["roundtrip_loss_pct"] > max_roundtrip_loss_pct:
        bad.append(f"потеря на круге покупка-продажа {out['roundtrip_loss_pct']:.1f}% выше {max_roundtrip_loss_pct:g}%")
    if bad:
        out["status"] = "RISK"
        out["notes"] += bad
    elif out["sell_impact_pct"] is None or out["roundtrip_loss_pct"] is None:
        out["status"] = "UNKNOWN"
    else:
        out["ok"], out["status"] = True, "SELLABLE"
        out["notes"].append(f"Маршрут продажи есть, влияние {out['sell_impact_pct']:.2f}%, потеря на круге {out['roundtrip_loss_pct']:.1f}% (по котировкам, не по факту)")
    return out


def _impact(q: dict) -> float | None:
    """Jupiter priceImpactPct is a fraction string ('0.0123' = 1.23%); None if absent."""
    try:
        return round(float(q["priceImpactPct"]) * 100, 4)
    except (KeyError, TypeError, ValueError):
        return None


async def fetch_actual(rpc: Rpc, sig: str, mint: str, side: str) -> float | None:
    """Best effort: actual fill from the confirmed transaction (buy: raw tokens, sell: SOL). None if unavailable."""
    import execq
    for _ in range(4):
        try:
            tx = await rpc("getTransaction", [sig, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0,
                                                    "commitment": "confirmed"}])
        except Exception:
            tx = None
        if tx:
            return execq.parse_fill(tx, address(), mint, side)
        await asyncio.sleep(1.5)
    return None
