import asyncio
import trader

def run(quotes, **kw):
    async def fake(http, inp, out, amount, bps):
        q = quotes.pop(0)
        if isinstance(q, Exception):
            raise q
        return q
    orig, trader._quote = trader._quote, fake
    try:
        return asyncio.run(trader.sellability(None, "M", 0.1, 300, **kw))
    finally:
        trader._quote = orig

def Q(out, imp="0.01"):
    return {"outAmount": str(out), "priceImpactPct": imp}

def test_sellable():
    r = run([Q(1000), Q(95_000_000, "0.02")])
    assert r["ok"] and r["status"] == "SELLABLE" and r["roundtrip_loss_pct"] == 5.0

def test_no_sell_route_blocks():
    r = run([Q(1000), RuntimeError("no route")])
    assert not r["ok"] and r["status"] == "RISK" and not r["route"]

def test_no_buy_route_blocks():
    assert run([RuntimeError("x")])["status"] == "RISK"

def test_high_impact_and_roundtrip_loss_block():
    r = run([Q(1000), Q(40_000_000, "0.2")])
    assert r["status"] == "RISK" and len(r["notes"]) == 2

def test_missing_impact_is_unknown_not_safe():
    r = run([Q(1000), {"outAmount": "95000000"}])
    assert not r["ok"] and r["status"] == "UNKNOWN"
