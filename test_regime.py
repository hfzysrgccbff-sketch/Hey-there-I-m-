import adv


def T(**k):
    base = dict(sol_h1=0.1, sol_h24=0.5, avg_liq=20000, base_status="NEUTRAL")
    return adv.regime_tags(**{**base, **k})["tags"]


def test_sideways():
    assert T() == ["SIDEWAYS"]


def test_high_vol_by_sol_moves_and_excludes_sideways():
    assert T(sol_h1=4.0) == ["HIGH_VOLATILITY"]
    assert T(sol_h24=-12.0) == ["HIGH_VOLATILITY"]


def test_high_vol_by_volume_spike():
    assert "HIGH_VOLATILITY" in T(vol_now=900, vol_hist=[100, 100, 100])
    assert "HIGH_VOLATILITY" not in T(vol_now=110, vol_hist=[100, 100, 100])


def test_low_liquidity_and_combination():
    assert "LOW_LIQUIDITY" in T(avg_liq=5000)
    assert T(avg_liq=5000, sol_h1=5.0) == ["HIGH_VOLATILITY", "LOW_LIQUIDITY"]


def test_missing_data_sets_no_tags():
    assert T(sol_h1=None, sol_h24=None, avg_liq=None) == []
    assert T(avg_liq=0) == ["SIDEWAYS"]          # 0 = unknown, not "low liquidity"


def test_not_sideways_when_trending():
    assert "SIDEWAYS" not in T(base_status="BULLISH")


def test_market_state_text_shows_tags():
    import main
    main.MARKET["state"] = {"status": "NEUTRAL", "score": 0.0, "notes": ["n"], "tags": ["SIDEWAYS"], "tag_notes": ["флэт"]}
    try:
        txt = main.market_state_text()
    finally:
        main.MARKET["state"] = None
    assert "Режимы: SIDEWAYS" in txt and "флэт" in txt
