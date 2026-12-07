import pytest
import strategies as st

S = lambda mode, **k: st.validate({"mode": mode, "rules": [
    {"metric": "liquidity", "op": ">=", "value": 5000, "weight": 3},
    {"metric": "buy_sell_ratio", "op": ">=", "value": 1.5, "weight": 1}], **k})


def test_and_or_score():
    row = {"liquidity": 9000, "buy_sell_ratio": 1.0}
    assert not st.evaluate(S("AND"), row)["match"]
    assert st.evaluate(S("OR"), row)["match"]
    assert st.evaluate(S("SCORE", min_score=70), row)["score"] == 75.0
    assert st.evaluate(S("SCORE", min_score=70), row)["match"]
    assert not st.evaluate(S("SCORE", min_score=80), row)["match"]


def test_missing_metric_is_unknown_not_pass():
    e = st.evaluate(S("AND"), {"liquidity": 9000, "buy_sell_ratio": None})
    assert not e["match"] and e["unknown"] == 1


def test_validation_errors():
    for bad in ({"mode": "XOR", "rules": []}, {"rules": []},
                {"rules": [{"metric": "zzz", "op": ">=", "value": 1}]},
                {"rules": [{"metric": "liquidity", "op": "~", "value": 1}]},
                {"rules": [{"metric": "liquidity", "op": ">=", "value": "x"}]},
                {"rules": [{"metric": "liquidity", "op": ">=", "value": 1, "weight": 0}]}):
        with pytest.raises(ValueError):
            st.validate(bad)


def test_backtest_outcomes_only_where_known():
    rows = [{"mint": "a", "liquidity": 9000, "buy_sell_ratio": 2, "pct": 50},
            {"mint": "b", "liquidity": 9000, "buy_sell_ratio": 2, "pct": None},
            {"mint": "c", "liquidity": 100, "buy_sell_ratio": 2, "pct": -10}]
    r = st.backtest(S("AND"), rows)
    assert r["matched"] == 2 and r["with_outcome"] == 1 and r["avg_pct"] == 50 and r["scanned"] == 3


def test_versions_append_and_cap():
    store = {}
    for _ in range(25):
        st.add_version(store, "x", S("AND"))
    v = store["x"]["versions"]
    assert len(v) == st.MAX_VERSIONS and v[-1]["v"] == 25
