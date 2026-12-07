import elite


def test_score_explains_factors_and_coverage():
    r = elite.gem_score(liquidity_usd=100_000, volume_24h_usd=200_000, holders=500,
                        top10_pct=35, top1_pct=8, dev_launches=1, dev_known=True,
                        price_change_1h_pct=5, price_change_24h_pct=12,
                        buys=80, sells=30, anti_rug_status="CLEAR")
    assert r["score"] is not None and 0 <= r["score"] <= 100
    assert r["confidence"] == 100
    assert r["components"]["Ликвидность"] is not None
    assert r["factors"]["holder_distribution"]
    assert "не прогноз" in r["notes"][-1]


def test_missing_data_is_not_silently_scored():
    r = elite.gem_score(liquidity_usd=10_000, anti_rug_status="UNKNOWN")
    assert r["confidence"] == 20
    assert r["score"] <= 69
    assert r["components"]["История разработчика"] is None


def test_critical_risk_caps_score():
    r = elite.gem_score(liquidity_usd=1_000_000, volume_24h_usd=5_000_000,
                        holders=10000, top10_pct=10, top1_pct=1,
                        dev_launches=0, dev_known=True, price_change_1h_pct=5,
                        price_change_24h_pct=10, buys=500, sells=10,
                        anti_rug_status="RISK", risk_flags=["sell"])
    assert r["score"] <= 25
    assert r["status"] == "LOW"


def test_empty_data_is_unknown():
    r = elite.gem_score()
    assert r["status"] == "UNKNOWN" and r["score"] is None and r["confidence"] == 0
