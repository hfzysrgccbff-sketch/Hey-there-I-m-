import asyncio
import execq

OWN, MINT = "OWNER", "MINT"


def test_slip_pct_sign_and_unknown():
    assert execq.slip_pct(100, 98) == 2.0          # worse than quote
    assert execq.slip_pct(100, 101) == -1.0        # better than quote
    assert execq.slip_pct(100, None) is None and execq.slip_pct(0, 5) is None


def test_parse_fill_buy():
    tx = {"meta": {"err": None,
                   "preTokenBalances": [{"owner": OWN, "mint": MINT, "uiTokenAmount": {"amount": "10"}}],
                   "postTokenBalances": [{"owner": OWN, "mint": MINT, "uiTokenAmount": {"amount": "110"}},
                                         {"owner": "X", "mint": MINT, "uiTokenAmount": {"amount": "999"}}]}}
    assert execq.parse_fill(tx, OWN, MINT, "buy") == 100.0


def test_parse_fill_sell_adds_fee_back():
    tx = {"transaction": {"message": {"accountKeys": [{"pubkey": OWN}, {"pubkey": "P"}]}},
          "meta": {"err": None, "fee": 5000, "preBalances": [1_000_000_000, 0], "postBalances": [1_499_995_000, 0]}}
    assert abs(execq.parse_fill(tx, OWN, MINT, "sell") - 0.5) < 1e-12


def test_parse_fill_failures_are_none():
    assert execq.parse_fill(None, OWN, MINT, "buy") is None
    assert execq.parse_fill({"meta": {"err": {"x": 1}}}, OWN, MINT, "buy") is None
    assert execq.parse_fill({"meta": {}, "transaction": {"message": {"accountKeys": []}}}, OWN, MINT, "sell") is None


def test_summarize_counts_unknown_separately():
    rows = [{"slip_pct": 1.0, "impact_pct": 0.5}, {"slip_pct": 3.0, "impact_pct": None}, {"slip_pct": None, "impact_pct": 1.0}]
    s = execq.summarize(rows)
    assert s["total"] == 3 and s["measured"] == 2 and s["unknown"] == 1
    assert s["avg_slip"] == 2.0 and s["worst_slip"] == 3.0 and s["avg_impact"] == 0.75
    assert execq.summarize([])["total"] == 0


def test_trader_buy_returns_quote_and_keeps_old_keys(monkeypatch):
    import trader

    async def q(http, i, o, a, bps):
        return {"outAmount": "500", "priceImpactPct": "0.0123"}

    async def send(http, rpc, quote, prio):
        return "SIG"
    monkeypatch.setattr(trader, "_quote", q)
    monkeypatch.setattr(trader, "_send", send)
    r = asyncio.run(trader.buy(None, None, "M", 0.1, 300, 1))
    assert r["sig"] == "SIG" and r["out_raw"] == 500 and r["spent_sol"] == 0.1
    assert r["quote"] == {"quoted": 500.0, "impact_pct": 1.23, "slippage_bps": 300}


def test_record_exec_and_text(tmp_path, monkeypatch):
    import main
    main.db.init(str(tmp_path))

    async def fa(rpc, sig, mint, side):
        return 95.0
    monkeypatch.setattr(main.trader, "fetch_actual", fa)
    asyncio.run(main.record_exec({"sig": "S", "quote": {"quoted": 100.0, "impact_pct": 0.4, "slippage_bps": 300}}, "buy", "M"))
    assert "+5.00%" in main.exec_quality_text()
