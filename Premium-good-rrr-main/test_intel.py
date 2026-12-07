import asyncio, tempfile
import db, intel

db.init(tempfile.mkdtemp())

def test_unknown_not_safe():
    assert intel.unknown("x")["status"] == "UNKNOWN"
    assert asyncio.run(intel.anti_sniper(None, {}, "", "m"))["status"] == "UNKNOWN"
    assert intel.dev_history({}, "m")["status"] == "UNKNOWN"
    assert intel.dev_history({"creator": "c"}, "m")["status"] == "UNKNOWN"
    assert intel.liquidity_status({}, 1, 1)["status"] == "UNKNOWN"
    assert intel.volume_manipulation([])["status"] == "UNKNOWN"
    assert intel.breakout([], None)["status"] == "UNKNOWN"
    assert intel.sell_assessment({}, None, None, False)["status"] == "UNKNOWN"
    assert intel.sell_assessment({"rugged": False}, None, "TimeoutError", True)["status"] == "UNKNOWN"
    assert intel.wallet_performance([])["status"] == "UNKNOWN"

def test_sell():
    assert intel.sell_assessment({"freezeAuthority": "x"}, {"priceImpactPct": "0"}, None, True)["status"] == "RISK"
    assert intel.sell_assessment({"transferFee": {"pct": 5}}, {"priceImpactPct": "0"}, None, True)["status"] == "WARN"
    assert intel.sell_assessment({"a": 1}, None, "no_route", True)["status"] == "RISK"
    assert intel.sell_assessment({"a": 1}, {"priceImpactPct": "0.01"}, None, True)["status"] == "CLEAR"

def test_snipers():
    b = [(f"w{i}", 100 + i % 2) for i in range(6)]
    r = intel.classify_snipers(b, 100, [{"owner": "w1", "pct": 4}])
    assert r["status"] == "RISK" and len(r["data"]["snipers"]) == 6

def test_liquidity():
    ev = intel.liquidity_events({"liq": 10000, "peak": 10000, "lp": 100}, 5000, 50)
    assert "REMOVED" in {k for k, _ in ev} and "LP_UNLOCK" in {k for k, _ in ev}
    assert intel.liquidity_events(None, 5, None) == []
    assert intel.liquidity_events({"liq": 1000, "peak": 1000}, 2000, None)[0][0] == "ADDED"

def test_wash():
    t = [{"tx_from_address": "a", "kind": k, "volume_in_usd": "100"} for k in ("buy", "sell") * 20]
    assert intel.volume_manipulation(t)["status"] == "RISK"
    t = [{"tx_from_address": f"w{i}", "kind": "buy" if i % 2 else "sell", "volume_in_usd": str(10 + i * 7.3)} for i in range(60)]
    assert intel.volume_manipulation(t)["status"] == "CLEAR"

def test_breakout():
    c = [[0, 1, 1.5, 1, 1.4, 500]] * 3 + [[0, 1, 1.1, 1, 1.0, 100]] * 9
    attrs = {"transactions": {"m5": {"buys": 30, "sells": 5, "buyers": 25}, "h1": {"buyers": 60}}}
    assert intel.breakout(c, attrs)["status"] == "BREAKOUT"
    assert intel.breakout([[0, 1, 1.1, 1, 1.0, 100]] * 12, None)["status"] == "NONE"

def test_migration_dedupe():
    p1 = [{"pairAddress": "A", "dexId": "pumpfun", "liquidity": {"usd": 5000}}]
    assert intel.migration_events("M", p1) == []  # baseline
    p2 = p1 + [{"pairAddress": "B", "dexId": "raydium", "liquidity": {"usd": 9000}}]
    ev = intel.migration_events("M", p2)
    assert len(ev) == 1 and ev[0]["from"] == "pumpfun" and ev[0]["to"] == "raydium"
    assert intel.migration_events("M", p2) == []  # no duplicate

def test_smart_and_dev():
    ev = [{"mint": f"t{i}", "side": s, "amount": 10, "price": p} for i in range(5) for s, p in (("buy", 1), ("sell", 2))]
    r = intel.wallet_performance(ev)
    assert r["status"] == "CLEAR" and r["data"]["win_rate"] == 100
    intel.record_dev_token("c", "old"); intel.set_dev_outcome("old", "SL")
    assert intel.dev_history({"creator": "c"}, "new")["status"] == "RISK"


def test_wallet_performance_fifo_and_partial_positions():
    events = []
    for i in range(5):
        events.extend([
            {"mint": f"fifo{i}", "side": "buy", "amount": 10, "price": 1},
            {"mint": f"fifo{i}", "side": "buy", "amount": 10, "price": 2},
            {"mint": f"fifo{i}", "side": "sell", "amount": 10, "price": 2},
            {"mint": f"fifo{i}", "side": "sell", "amount": 10, "price": 3},
        ])
    r = intel.wallet_performance(events)
    assert r["status"] == "CLEAR"
    assert r["data"]["closed"] == 5
    assert r["data"]["avg_pnl"] == 66.67
    assert r["data"]["realized_pnl_usd"] == 100

    partial = intel.wallet_performance([
        {"mint": "open", "side": "buy", "amount": 10, "price": 1},
        {"mint": "open", "side": "sell", "amount": 5, "price": 2},
    ], min_closed=1)
    assert partial["status"] == "UNKNOWN"
    assert partial["data"]["partial"] == 1
    assert partial["data"]["open_tokens"] == 1


def test_wallet_performance_ignores_unmatched_sells_and_bad_events():
    events = []
    for i in range(5):
        events.extend([
            {"mint": f"m{i}", "side": "buy", "amount": 1, "price": 1},
            {"mint": f"m{i}", "side": "sell", "amount": 2, "price": 2},
        ])
    events.append({"mint": "bad", "side": "buy", "amount": 0, "price": 1})
    r = intel.wallet_performance(events)
    assert r["data"]["closed"] == 5
    assert r["data"]["unmatched_sell_qty"] == 5
    assert r["data"]["invalid_events"] == 1
    assert any("комиссии" in note for note in r["notes"])
