import asyncio
import time

import db
import intel


def run(c):
    return asyncio.run(c)


def test_breakout_new_token_uses_transactions():
    attrs = {"transactions": {"m5": {"buys": 40, "sells": 10, "buyers": 30}, "h1": {"buyers": 60}}}
    r = intel.breakout([[0, 1, 1, 1, 1, 10]] * 3, attrs)
    assert r["status"] in ("WATCH", "BREAKOUT") and "свечей мало" in r["notes"][0]
    assert intel.breakout([], None)["status"] == "UNKNOWN"


def test_anti_sniper_long_history_falls_back_to_rugcheck():
    async def rpc(method, params):
        return [{"signature": f"s{i}", "slot": i} for i in range(1000)]
    rep = {"topHolders": [{"owner": "a", "pct": 5, "insider": True}]}
    r = run(intel.anti_sniper(rpc, rep, "pool", "mint"))
    assert r["status"] == "WARN" and "длинная история" in r["notes"][-1]
    assert run(intel.anti_sniper(rpc, {"topHolders": [{"owner": "a", "pct": 5}]}, "pool", "m"))["status"] == "CLEAR"


def test_smart_money_without_early_is_none_not_unknown(tmp_path):
    db.init(str(tmp_path))
    assert intel.smart_money_check([], None, ["x"])["status"] == "NONE"


def test_dev_history_rpc_fresh_wallet(tmp_path):
    db.init(str(tmp_path))
    async def rpc(method, params):
        return [{"signature": "s", "blockTime": int(time.time()) - 3600}] * 3
    r = run(intel.dev_history_rpc(rpc, {"creator": "c"}, "m"))
    assert r["status"] == "WARN"


def test_volume_falls_back_to_rpc():
    async def fetch(*a, **k):
        raise RuntimeError("429")
    async def rpc(method, params):
        if method == "getSignaturesForAddress":
            return [{"signature": f"s{i}"} for i in range(30)]
        i = int(params[0][1:])
        w = f"w{i}"
        pre = [{"owner": w, "mint": "m", "uiTokenAmount": {"uiAmount": 0}}]
        post = [{"owner": w, "mint": "m", "uiTokenAmount": {"uiAmount": 100 + i}}]
        return {"transaction": {"message": {"accountKeys": [{"pubkey": w}]}}, "meta": {"preTokenBalances": pre, "postTokenBalances": post}}
    r = run(intel.volume_check(fetch, "pool", rpc, "m", 1.0))
    assert r["status"] != "UNKNOWN" and "RPC" in r["notes"][0]
