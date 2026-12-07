import anti_rug


def test_missing_report_is_unknown():
    r = anti_rug.analyze(None)
    assert r["status"] == "UNKNOWN" and r["score"] is None


def test_missing_authority_fields_are_unknown_not_revoked():
    r = anti_rug.analyze({"topHolders": [], "markets": [], "risks": []})
    assert r["checks"]["mintAuthority"]["status"] == "UNKNOWN"
    assert r["checks"]["freezeAuthority"]["status"] == "UNKNOWN"


def test_active_authorities_and_concentration_raise_risk():
    report = {
        "mintAuthority": "mint-wallet", "freezeAuthority": "freeze-wallet",
        "topHolders": [{"owner": f"w{i}", "pct": 12 if i == 0 else 8, "insider": i < 2} for i in range(10)],
        "knownAccounts": {}, "markets": [{"lp": {"lpLockedPct": 5}}],
        "risks": [{"name": "Danger", "level": "danger"}], "rugged": False,
    }
    r = anti_rug.analyze(report)
    assert r["status"] == "RISK"
    assert r["checks"]["freezeAuthority"]["status"] == "RISK"
    assert r["checks"]["liquidity_lock"]["status"] == "RISK"
    assert r["score"] is not None


def test_null_authority_means_revoked_and_liquidity_drop_is_detected():
    report = {"mintAuthority": None, "freezeAuthority": None, "topHolders": [],
              "markets": [{"lp": {"lpLockedPct": 90}}], "risks": [], "rugged": False}
    r = anti_rug.analyze(report, liquidity_usd=40000, previous_liquidity_usd=100000)
    assert r["checks"]["mintAuthority"]["status"] == "CLEAR"
    assert r["checks"]["liquidity_change"]["status"] == "RISK"
