import portfolio

def test_paper_view_values_and_risks():
    st = {"equity": 1000, "cash": 200, "realized_usd": 5, "pnl_pct": 0, "dd_now": 12, "max_dd": 15}
    pos = [{"status": "open", "symbol": "A", "qty": 100, "current_price": 5, "size": 400, "pnl_usd": 100},
           {"status": "closed", "symbol": "B", "pnl_usd": -3}]
    v = portfolio.paper_view(st, pos)
    assert v["positions_value"] == 500 and v["unrealized"] == 100 and v["allocation"][0]["pct"] == 50.0
    assert len(v["risks"]) == 2 and len(v["closed"]) == 1

def test_none_when_no_account_and_live_never_mixed():
    assert portfolio.paper_view(None, []) is None
    lv = portfolio.live_view({"configured": True, "balance": 1.5, "realized_sol": 0.2, "positions": []})
    assert lv["currency"] == "SOL" and lv["unrealized"] is None
