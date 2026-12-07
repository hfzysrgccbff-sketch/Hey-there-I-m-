import asyncio
import backtest as bt
import candles

CFG = dict(tp1_pct=50, tp2_pct=100, tp3_pct=200, sl_pct=30, tp1_sell_pct=50, tp2_sell_pct=30,
           size_usd=100, fee_pct=0, slip_pct=0, liquidity=1e12)


def C(o, h, l, c, ts=0):
    return {"ts": ts, "o": o, "h": h, "l": l, "c": c}


def test_stop_loss_pnl():
    r = bt.simulate(1.0, [C(1, 1.1, 0.6, 0.7)], CFG)
    assert r["exit"] == "SL" and abs(r["pnl_pct"] + 30) < 0.01


def test_stop_first_when_both_touched():
    r = bt.simulate(1.0, [C(1, 3.5, 0.6, 1)], CFG)
    assert r["exit"] == "SL" and r["tps"] == []


def test_tp_ladder_then_timeout_at_close():
    # TP1 (+50%): sell 50%; TP2 (+100%): sell 30% of initial; rest 20% at final close 1.2
    r = bt.simulate(1.0, [C(1, 1.6, 0.95, 1.4), C(1.4, 2.1, 1.3, 1.5), C(1.5, 1.6, 1.1, 1.2)], {**CFG, "max_hold_candles": 3})
    assert r["tps"] == [1, 2]
    expected = 100 * (0.5 * 1.5 + 0.3 * 2.0 + 0.2 * 1.2) - 100
    assert abs(r["pnl_usd"] - expected) < 0.01 and r["exit"] == "TIMEOUT"


def test_gap_down_fills_at_open_not_stop():
    r = bt.simulate(1.0, [C(0.5, 0.55, 0.4, 0.5)], CFG)
    assert abs(r["pnl_pct"] + 50) < 0.01


def test_costs_reduce_pnl():
    free = bt.simulate(1.0, [C(1, 1.6, 0.95, 1.4)], {**CFG, "max_hold_candles": 1})
    paid = bt.simulate(1.0, [C(1, 1.6, 0.95, 1.4)], {**CFG, "max_hold_candles": 1, "fee_pct": 1, "slip_pct": 2})
    assert paid["pnl_usd"] < free["pnl_usd"]


def test_no_data_is_none():
    assert bt.simulate(1.0, [], CFG) is None and bt.simulate(0, [C(1, 1, 1, 1)], CFG) is None


def test_summarize_verdicts():
    res = [{"pnl_usd": 10, "pnl_pct": 10, "exit": "TP3"}] * 20 + [{"pnl_usd": -30, "pnl_pct": -30, "exit": "SL"}] * 5
    s = bt.summarize(res)
    assert s["verdict"] == "INSUFFICIENT" and s["win_rate"] == 80.0 and s["max_drawdown_usd"] == 150.0
    big = bt.summarize(res * 2)
    assert big["verdict"] == "POSITIVE" and big["n"] == 50
    assert bt.summarize([{"pnl_usd": -1, "pnl_pct": -1, "exit": "SL"}] * 40)["verdict"] == "NEGATIVE"
    assert bt.summarize([])["verdict"] == "UNKNOWN"


import time
B = int(time.time()) - 86400


def payload(rows):
    return {"data": {"attributes": {"ohlcv_list": rows}}}


def test_parse_skips_bad_rows_and_sorts():
    rows = candles.parse(payload([[300, 1, 2, 0.5, 1.5, 9], [100, 1, 1, 1, 1, 0], [200, 0, 1, 1, 1], ["x"], [400, 1, 0.5, 2, 1]]))
    assert [r["ts"] for r in rows] == [100, 300]


def test_load_caches_and_requires_coverage(tmp_path):
    import db
    db.init(str(tmp_path))
    calls = []

    async def gj(url, params=None):
        calls.append(params)
        return payload([[B + 300 * i, 1, 1.1, 0.9, 1, 5] for i in range(10)][::-1])
    first = asyncio.run(candles.load(gj, "P", B, B + 2000, 5))
    assert first and first[0]["ts"] == B and len(calls) == 1
    again = asyncio.run(candles.load(gj, "P", B, B + 2000, 5))
    assert again == first and len(calls) == 1          # served from cache
    assert asyncio.run(candles.load(gj, "P", B - 5000, B + 2000, 5)) is None   # data does not reach back to the signal


def test_load_failure_is_none(tmp_path):
    import db
    db.init(str(tmp_path))

    async def bad(url, params=None):
        raise RuntimeError("429")
    assert asyncio.run(candles.load(bad, "Q", 0, 100, 5)) is None


def test_run_backtest_end_to_end(tmp_path, monkeypatch):
    import main
    main.db.init(str(tmp_path))
    now = 1_900_000_000
    sig_ts = now - 7200
    monkeypatch.setattr(main, "OWNER_CHAT_ID", "1")
    monkeypatch.setattr(main.time, "time", lambda: now)
    from datetime import datetime, timezone
    trade = {"mint": "M", "symbol": "S", "pool": "POOL", "entry": 1.0, "liq": 1e9, "found_at": datetime.fromtimestamp(sig_ts, timezone.utc).isoformat()}
    monkeypatch.setattr(main, "TRADES", [trade, {"mint": "X", "symbol": "NP", "entry": 1.0, "found_at": trade["found_at"]}])

    async def gj(url, params=None):
        return payload([[sig_ts + 300 * (i + 1), 1.0, 1.0 + 0.02 * i, 0.99, 1.0, 1] for i in range(60)][::-1])
    monkeypatch.setattr(main, "get_json", gj)
    res = asyncio.run(main.run_backtest("1", 5))
    assert res["total_signals"] == 1 and res["summary"]["n"] == 1
    txt = main.backtest_text(res)
    assert "Бэктест" in txt and "вердикта нет" in txt


def R(p):
    return {"pnl_pct": p, "pnl_usd": p}


def test_compare_needs_sample_and_clear_difference():
    small = bt.compare([(R(0), R(10))] * 5)
    assert small["verdict"] == "INSUFFICIENT" and small["avg_diff"] == 10 and small["b_better"] == 5
    noisy = [(R(0), R(d)) for d in ([20, -20] * 20)]
    assert bt.compare(noisy)["verdict"] == "NO_CLEAR_DIFFERENCE"
    clear = [(R(0), R(5 + (i % 3))) for i in range(40)]
    assert bt.compare(clear)["verdict"] == "B_BETTER"
    assert bt.compare([(R(5 + (i % 3)), R(0)) for i in range(40)])["verdict"] == "A_BETTER"
    assert bt.compare([])["verdict"] == "UNKNOWN"
    assert bt.compare([(None, R(1))])["verdict"] == "UNKNOWN"


def test_parse_ab():
    import main
    over, n = main.parse_ab(["tp1=40", "sl=20", "n=99", "hold=100"])
    assert over == {"tp1_pct": 40.0, "sl_pct": 20.0, "max_hold_candles": 100} and n == 40
    import pytest
    for bad in (["sl=0"], ["tp1=abc"], ["zzz=1"], [], ["n=5"]):
        with pytest.raises(ValueError):
            main.parse_ab(bad)


def test_run_ab_same_candles_and_text(tmp_path, monkeypatch):
    import main
    from datetime import datetime, timezone
    main.db.init(str(tmp_path))
    now = 1_900_000_000
    sig_ts = now - 7200
    monkeypatch.setattr(main, "OWNER_CHAT_ID", "1")
    monkeypatch.setattr(main.time, "time", lambda: now)
    trade = {"mint": "M", "symbol": "S", "pool": "POOL", "entry": 1.0, "liq": 1e9,
             "found_at": datetime.fromtimestamp(sig_ts, timezone.utc).isoformat()}
    monkeypatch.setattr(main, "TRADES", [trade])
    calls = []

    async def gj(url, params=None):
        calls.append(1)
        return payload([[sig_ts + 300 * (i + 1), 1.0, 1.0 + 0.02 * i, 0.99, 1.0, 1] for i in range(60)][::-1])
    monkeypatch.setattr(main, "get_json", gj)
    res = asyncio.run(main.run_ab("1", {"sl_pct": 5.0}, 5))
    assert len(calls) == 1                      # candles fetched once for both variants
    assert res["cmp"]["n"] == 1 and res["cfg_b"]["sl_pct"] == 5.0 and res["cfg_a"]["sl_pct"] != 5.0
    assert "вердикта нет" in main.ab_text(res)


def test_advisor_points_to_verification():
    import strategy_lab as lab
    r = lab.parameter_advice({"status": "ESTIMATE", "sample_size": 25, "avg_return_pct": -5, "win_rate_pct": 30})
    assert "/ab" in r["verify"]
