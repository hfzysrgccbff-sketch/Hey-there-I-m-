import pnl_analytics as pa


def P(sym, pnl, reason, closed, pct=None):
    return {"status": "closed", "symbol": sym, "mint": sym, "pnl_usd": pnl, "pnl_pct": pct if pct is not None else pnl * 2,
            "reason": reason, "closed": closed, "fees": 1.0, "size": 50}


def test_empty_is_none_not_zero():
    r = pa.analyze([])
    assert r["pnl_usd"] is None and r["win_rate"] is None and r["curve"] == []


def test_metrics():
    r = pa.analyze([P("A", 10, "TP3", "2026-01-01T01"), P("B", -5, "SL", "2026-01-01T02"),
                    P("C", -5, "SL", "2026-01-02T01"), P("D", 20, "TP2", "2026-01-02T02")])
    assert r["pnl_usd"] == 20 and r["win_rate"] == 50.0 and r["profit_factor"] == 3.0
    assert r["max_loss_streak"] == 2 and r["curve"][-1]["cum_usd"] == 20
    assert r["best"]["key"] == "D" and r["worst"]["key"] in ("B", "C")
    assert [d["key"] for d in r["by_day"]] == ["2026-01-01", "2026-01-02"]


def test_no_losses_profit_factor_undefined():
    r = pa.analyze([P("A", 10, "TP1", "2026-01-01")])
    assert r["profit_factor"] is None and "profit_factor_note" in r


def test_open_positions_not_counted_and_csv():
    pos = [P("A", 10, "TP1", "x"), {"status": "open", "symbol": "O", "fees": 0.5}]
    assert pa.analyze(pos)["closed"] == 1 and pa.analyze(pos)["open"] == 1
    assert pa.to_csv(pos).decode().count("\n") == 3
