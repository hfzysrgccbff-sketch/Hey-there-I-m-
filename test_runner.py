import time
import runner

NOW = time.time() * 1000


def dex(**k):
    base = {"priceUsd": "0.001", "fdv": 200000, "pairCreatedAt": NOW - 40 * 60000,
            "priceChange": {"m5": 5, "h1": 40},
            "txns": {"m5": {"buys": 60, "sells": 20}, "h1": {"buys": 240, "sells": 200}},
            "liquidity": {"usd": 40000}, "volume": {"m5": 8000, "h1": 24000}}
    base.update(k)
    return base


CLEAR = {"status": "CLEAR", "unique_buyers": 55, "flags": []}


def test_candidate_needs_safety_and_momentum():
    r = runner.detect(dex(), rug_ok=True, flow_result=CLEAR, regime_status="BULLISH", now_ms=NOW,
                      smart_holders=[], dev_result={"status": "CLEAR", "notes": []})
    assert r["signal"] == "CANDIDATE" and r["confidence"] == "HIGH" and r["reasons"]
    assert "RugCheck" in r["sources"] and "RPC pool transactions" in r["sources"]


def test_failed_rug_is_avoid():
    assert runner.detect(dex(), rug_ok=False, flow_result=CLEAR, now_ms=NOW)["signal"] == "AVOID"


def test_unknown_rug_never_candidate():
    r = runner.detect(dex(), rug_ok=None, flow_result=CLEAR, regime_status="BULLISH", now_ms=NOW)
    assert r["signal"] != "CANDIDATE" and any("Anti-Rug" in u for u in r["unknown"])


def test_risky_flow_is_avoid():
    f = {"status": "RISK", "flags": ["3 кошелька дают 80% покупок"]}
    assert runner.detect(dex(), rug_ok=True, flow_result=f, now_ms=NOW)["signal"] == "AVOID"


def test_missing_flow_reported_unknown():
    r = runner.detect(dex(), rug_ok=True, now_ms=NOW)
    assert any("RPC" in u for u in r["unknown"]) and r["confidence"] != "HIGH"


def test_late_vertical_pump_is_not_candidate():
    r = runner.detect(dex(priceChange={"m5": 30, "h1": 400}), rug_ok=True, flow_result=CLEAR, now_ms=NOW)
    assert any("поздний" in x for x in r["risks"])


def test_no_price_unknown_and_empty_data():
    assert runner.detect({}, rug_ok=True)["signal"] == "UNKNOWN"
    assert runner.detect({"priceUsd": "1"}, rug_ok=True, now_ms=NOW)["signal"] == "UNKNOWN"


def test_old_pair_flagged():
    r = runner.detect(dex(pairCreatedAt=NOW - 48 * 3600000), rug_ok=True, now_ms=NOW)
    assert any("не ранний" in x for x in r["risks"])


def test_dev_risk_is_avoid_and_warn_blocks_candidate():
    risk = {"status": "RISK", "notes": ["прошлых токенов этого дева с SL/rug: 2"]}
    r = runner.detect(dex(), rug_ok=True, flow_result=CLEAR, dev_result=risk, now_ms=NOW)
    assert r["signal"] == "AVOID" and any(x.startswith("дев:") for x in r["risks"])
    warn = {"status": "WARN", "notes": ["создатель держит 12% supply"]}
    assert runner.detect(dex(), rug_ok=True, flow_result=CLEAR, dev_result=warn, now_ms=NOW)["signal"] != "CANDIDATE"


def test_smart_money_presence_is_reason_not_proof():
    r = runner.detect(dex(), rug_ok=True, flow_result=CLEAR, smart_holders=["Whale1"], now_ms=NOW)
    assert any("Whale1" in x and "не измеренный приток" in x for x in r["reasons"])
    none = runner.detect(dex(), rug_ok=True, smart_holders=None, now_ms=NOW)
    assert any("Smart Money не проверен" in u for u in none["unknown"])
    empty = runner.detect(dex(), rug_ok=True, smart_holders=[], now_ms=NOW)
    assert not any("Smart Money не проверен" in u for u in empty["unknown"])
