import entry


def dex(**k):
    base = {"priceUsd": "0.001", "priceChange": {"m5": 2, "h1": 20, "h6": 30},
            "txns": {"m5": {"buys": 40, "sells": 20}, "h1": {"buys": 300, "sells": 200}},
            "liquidity": {"usd": 60000}, "volume": {"m5": 6000, "h1": 30000}}
    base.update(k)
    return base


def test_favorable_needs_safety_and_pros():
    r = entry.assess(dex(), rug_ok=True, regime_status="BULLISH")
    assert r["verdict"] == "FAVORABLE" and r["risk"] == "LOW" and r["zone"]


def test_rug_fail_always_avoid():
    assert entry.assess(dex(), rug_ok=False)["verdict"] == "AVOID"


def test_unknown_rug_is_never_favorable():
    r = entry.assess(dex(), rug_ok=None)
    assert r["verdict"] == "UNKNOWN" and any("Anti-Rug" in u for u in r["unknown"])


def test_missing_price_unknown():
    assert entry.assess({}, rug_ok=True)["verdict"] == "UNKNOWN"


def test_extended_runner_waits_for_pullback():
    r = entry.assess(dex(priceChange={"m5": 5, "h1": 300, "h6": 400}), rug_ok=True)
    assert r["verdict"] == "WAIT" and "откат" in r["zone"]["basis"]


def test_sell_pressure_and_low_liq_raise_risk():
    r = entry.assess(dex(txns={"m5": {"buys": 10, "sells": 30}, "h1": {"buys": 100, "sells": 300}},
                         liquidity={"usd": 2000}, priceChange={"m5": -20, "h1": 5, "h6": 0}), rug_ok=True)
    assert r["verdict"] in ("AVOID", "WAIT") and r["risk"] in ("MEDIUM", "HIGH")


def test_zone_uses_implied_levels():
    r = entry.assess(dex(priceChange={"m5": 10, "h1": 20, "h6": 0}), rug_ok=True)
    assert abs(r["zone"]["low"] - 0.001 / 1.10) < 1e-12 and r["zone"]["high"] == 0.001


def test_regime_penalties():
    a = entry.assess(dex(), rug_ok=True)
    b = entry.assess(dex(), rug_ok=True, regime_tags=["HIGH_VOLATILITY", "LOW_LIQUIDITY"], regime_status="BEARISH")
    assert b["cons"] and len(b["cons"]) > len(a["cons"])


def test_entry_report_formats(monkeypatch):
    import asyncio, main

    async def pairs(m):
        return [dex() | {"baseToken": {"name": "A<b>", "symbol": "AB"}}]

    async def rr(m, fresh=False):
        return {}
    monkeypatch.setattr(main, "get_dex_pairs", pairs)
    monkeypatch.setattr(main, "rug_report", rr)
    out = asyncio.run(main.entry_report("x" * 40))
    assert "UNKNOWN" in out and "A&lt;b&gt;" in out and "автопокупки нет" in out.lower()
