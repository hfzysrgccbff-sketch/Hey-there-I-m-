import intel


def test_unknown_without_creator():
    assert intel.dev_trust("", [])["status"] == "UNKNOWN"


def test_unknown_with_empty_history():
    assert intel.dev_trust("D", [])["status"] == "UNKNOWN"


def test_high_risk_two_bad():
    assert intel.dev_trust("D", ["SL", "RUG", "WIN"])["status"] == "HIGH RISK"


def test_suspicious_one_bad_or_big_balance():
    assert intel.dev_trust("D", ["SL", "WIN", "WIN"])["status"] == "SUSPICIOUS"
    assert intel.dev_trust("D", ["WIN"], balance_pct=15)["status"] == "SUSPICIOUS"


def test_trusted_and_neutral():
    assert intel.dev_trust("D", ["WIN", "WIN", "WIN"])["status"] == "TRUSTED HISTORY"
    assert intel.dev_trust("D", ["FLAT"])["status"] == "NEUTRAL"


def test_rugged_now():
    assert intel.dev_trust("D", [], rugged_now=True)["status"] == "HIGH RISK"


def test_simultaneous_buys():
    ev = [{"wallet": "a", "mint": "M", "side": "buy", "ts": "2026-01-01T00:00:00+00:00"},
          {"wallet": "b", "mint": "M", "side": "buy", "ts": "2026-01-01T00:10:00+00:00"},
          {"wallet": "c", "mint": "M", "side": "buy", "ts": "2026-01-01T05:00:00+00:00"},
          {"wallet": "a", "mint": "N", "side": "buy", "ts": "2026-01-01T00:00:00+00:00"},
          {"wallet": "b", "mint": "N", "side": "sell", "ts": "2026-01-01T00:01:00+00:00"}]
    r = intel.simultaneous_buys(ev)
    assert len(r) == 1 and r[0]["mint"] == "M" and r[0]["wallets"] == ["a", "b"]
