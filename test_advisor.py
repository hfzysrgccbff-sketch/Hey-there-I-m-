import advisor
import backtest

CFG = dict(tp1_pct=50, tp2_pct=100, tp3_pct=200, sl_pct=30, tp1_sell_pct=50, tp2_sell_pct=30,
           size_usd=100, fee_pct=0, slip_pct=0)


def C(o, h, l, c):
    return {"ts": 0, "o": o, "h": h, "l": l, "c": c}


def test_candidates_respect_ordering_and_bounds():
    cs = advisor.candidates(CFG)
    assert cs and all(c["over"] for c in cs)
    for c in cs:
        t = {**CFG, **c["over"]}
        assert t["tp1_pct"] < t["tp2_pct"] < t["tp3_pct"] and 1 <= t["sl_pct"] <= 99
    assert not advisor.candidates({**CFG, "sl_pct": 0, "tp1_pct": 0, "tp2_pct": 0, "tp3_pct": 0})


def test_insufficient_sample_gives_no_advice():
    items = [(1.0, 1e12, [C(1, 1.1, 0.9, 1)])] * 20
    r = advisor.verify(items, CFG)
    assert r["status"] == "INSUFFICIENT" and r["results"] == []


def test_confirms_only_with_holdout():
    # price dips 20% then recovers to +45%: a 30% stop survives, a tighter (21%) stop is hit.
    path = [C(1, 1.0, 0.8, 0.85), C(0.85, 1.45, 0.85, 1.4)]
    items = [(1.0, 1e12, path)] * 60
    r = advisor.verify(items, CFG)
    by = {x["label"]: x for x in r["results"]}
    assert by["SL 30 → 21%"]["status"] == "NOT_BETTER"  # tighter stop is worse
    # identical signals -> a wider SL cannot differ in result, so nothing is falsely confirmed
    assert r["status"] == "NO_CONFIRMED_CHANGE"


def test_confirmed_when_better_on_both_parts():
    # +40% peak then crash: lower TP1 (35) captures profit; default TP1 50 never fills and exits at SL-ish close.
    path = [C(1, 1.4, 0.95, 1.3), C(1.3, 1.31, 0.5, 0.6)]
    vary = [(1.0 + i * 1e-9, 1e12, path) for i in range(60)]
    cfg = {**CFG, "tp1_pct": 50}
    r = advisor.verify(vary, cfg)
    ok = [x for x in r["results"] if x["status"] == "CONFIRMED"]
    assert r["status"] == "CONFIRMED"
    assert any(x["over"].get("tp1_pct") == 35.0 for x in ok)
