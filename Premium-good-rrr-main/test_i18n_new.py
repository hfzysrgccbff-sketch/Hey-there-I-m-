import asyncio
import re

import i18n

CYR = re.compile("[А-Яа-яЁё]")


def en(text):
    i18n.LANG = "en"
    try:
        return i18n.tr(text)
    finally:
        i18n.LANG = "ru"


def test_entry_report_fully_translated(monkeypatch):
    import main
    from test_entry import dex

    async def pairs(m):
        return [dex(priceChange={"m5": 30, "h1": 200, "h6": 0}) | {"baseToken": {"name": "A", "symbol": "AB"}}]

    async def rr(m, fresh=False):
        return {}
    monkeypatch.setattr(main, "get_dex_pairs", pairs)
    monkeypatch.setattr(main, "rug_report", rr)
    monkeypatch.setitem(main.MARKET, "state", {"status": "BEARISH", "tags": ["HIGH_VOLATILITY", "LOW_LIQUIDITY"], "tag_notes": []})
    out = en(asyncio.run(main.entry_report("x" * 40)))
    assert not CYR.search(out), CYR.findall(out)


def test_market_text_and_live_audit_and_execq_translated(tmp_path):
    import main
    main.db.init(str(tmp_path))
    main.MARKET["state"] = {"status": "NEUTRAL", "score": 0.1, "notes": [], "tags": ["SIDEWAYS"], "tag_notes": []}
    try:
        assert not CYR.search(en(main.market_state_text()))
    finally:
        main.MARKET["state"] = None
    out = en(main.live_audit_text())
    assert not CYR.search(out), CYR.findall(out)
    assert not CYR.search(en(main.exec_quality_text()))
    with main.db._lock:
        main.db.db().execute("INSERT INTO exec_quality(ts,side,mint,sig,quoted,actual,slip_pct,impact_pct) VALUES ('t','sell','M','S',1,0.9,10,1)")
    assert not CYR.search(en(main.exec_quality_text()))


def test_risk_reasons_and_miniapp_cards_translated():
    import risk
    for txt in (risk.entry_gate(positions=[], equity=100, start_equity=100, mint="M", size_usd=10, kill_switch=True)[1],
                risk.entry_gate(positions=[{"status": "open", "mint": "M"}], equity=100, start_equity=100, mint="M", size_usd=10)[1],
                risk.correlation_gate(1, "N", ["A"], [{"mint": m, "wallet": w, "buys": 1} for m in ("N", "A") for w in "abc"])[1]):
        assert not CYR.search(en(txt)), txt
    for card in ("Реальный PnL · Live", "Paper PnL · виртуально", "Гипотетический PnL · сигналы", "Режимы",
                 "Live выключен — реальных сделок нет", "+1.0% к старту $1000; реализовано +$0; комиссии и проскальзывание учтены"):
        assert not CYR.search(en(card)), card


def test_backtest_and_ab_texts_translated(tmp_path):
    import main
    from test_backtest import R
    import backtest as bt
    main.db.init(str(tmp_path))
    cfg = {"tp1_pct": 50, "tp2_pct": 100, "tp3_pct": 200, "sl_pct": 30, "tp1_sell_pct": 50, "tp2_sell_pct": 30,
           "size_usd": 100, "fee_pct": 1, "slip_pct": 1, "max_hold_candles": 288}
    res = [{"pnl_usd": 5, "pnl_pct": 5, "exit": "SL"}] * 3
    sm = bt.summarize(res, {"нет свечей": 2})
    t1 = main.backtest_text({"summary": sm, "total_signals": 5, "cfg": cfg})
    cmp_ = bt.compare([(R(1), R(3))] * 3)
    t2 = main.ab_text({"cmp": cmp_, "cfg_a": cfg, "cfg_b": {**cfg, "sl_pct": 10}, "skipped": {"нет свечей": 1}, "total_signals": 4})
    t3 = main.backtest_text({"summary": bt.summarize([], {"нет свечей": 2}), "total_signals": 2, "cfg": cfg})
    for t in (t1, t2, t3):
        out = en(t)
        assert not CYR.search(out), CYR.findall(out)
