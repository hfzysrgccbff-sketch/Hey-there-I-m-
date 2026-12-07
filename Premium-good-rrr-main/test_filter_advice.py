import filter_advice as fa


def rr(reason, verdict="COSTLY"):
    return {"reason": reason, "verdict": verdict, "runner_rate": 40.0, "dump_rate": 10.0, "priced": 25}


def test_strict_reports_costly_non_safety_only():
    out = fa.too_strict([rr("min_liquidity"), rr("RugCheck risk"), rr("Anti-Rug"), rr("max_age", "MIXED"), rr("mint authority"), rr("WASH_TRADING"), rr("DUPLICATE_STRONG"), rr("UNIFIED_UNKNOWN"), rr("SELLABILITY"), rr("ANTI_RUG"), rr("RUGCHECK")])
    assert [x["filter"] for x in out] == ["min_liquidity"]
    assert [x["filter"] for x in fa.too_strict([rr("LIQUIDITY_OR_VOLUME"), rr("FDV")])] == ["LIQUIDITY_OR_VOLUME", "FDV"]


def test_weak_needs_sample_and_gap():
    sig = [{"liq": i, "pnl_pct": -10 if i < 15 else 20} for i in range(30)]
    out = fa.too_weak(sig)
    assert out and out[0]["filter"] == "liq" and out[0]["win_rate_low"] == 0.0
    assert fa.too_weak(sig[:15]) == []


def test_weak_no_gap_no_advice():
    sig = [{"liq": i, "pnl_pct": 5 if i % 2 else -5} for i in range(40)]
    assert fa.too_weak(sig) == []


def test_missing_values_ignored():
    assert fa.too_weak([{"liq": None, "pnl_pct": 1}] * 50) == []
    assert fa.advise([], [])["status"] == "NO_FINDINGS"


def test_strategy_lab_payload_includes_filter_advice(tmp_path):
    import db
    import main
    db.init(str(tmp_path))
    p = main.strategy_lab_payload(main.OWNER_CHAT_ID, True, {}, {})
    assert p["filter_advice"]["status"] == "NO_FINDINGS"
