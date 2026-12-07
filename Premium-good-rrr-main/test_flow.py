import asyncio, flow, db


def tx(signer, mint, pre, post, slot=1, err=None):
    tb = lambda v: [{"owner": signer, "mint": mint, "uiTokenAmount": {"uiAmount": v}}]
    return {"slot": slot, "transaction": {"message": {"accountKeys": [{"pubkey": signer}]}},
            "meta": {"err": err, "preTokenBalances": tb(pre), "postTokenBalances": tb(post)}}


def ev(w, side, slot):
    return {"wallet": w, "side": side, "slot": slot}


def test_classify():
    assert flow.classify_tx(tx("A", "M", 0, 5), "M")["side"] == "buy"
    assert flow.classify_tx(tx("A", "M", 5, 1), "M")["side"] == "sell"
    assert flow.classify_tx(tx("A", "M", 5, 5), "M") is None
    assert flow.classify_tx(tx("A", "M", 0, 5, err={"x": 1}), "M") is None
    assert flow.classify_tx(tx("A", "OTHER", 0, 5), "M") is None
    assert flow.classify_tx(None, "M") is None


def test_unknown_when_few_events():
    r = flow.analyze([ev("a", "buy", 1)])
    assert r["status"] == "UNKNOWN" and r["unique_buyers"] == 1


def test_healthy_window_clear():
    evs = [ev(f"w{i}", "buy" if i % 3 else "sell", i) for i in range(40)]
    r = flow.analyze(evs)
    assert r["status"] == "CLEAR" and r["unique_buyers"] > 20 and r["flags"] == []


def test_wash_like_window_flags():
    evs = [ev("a", "buy", i // 10) for i in range(15)] + [ev("b", "buy", 9) for i in range(10)] + [ev("c", "buy", 9) for i in range(10)]
    r = flow.analyze(evs)
    assert r["status"] in ("WARN", "RISK") and r["flags"]
    assert r["top3_buy_share_pct"] == 100.0


def test_cohorts_need_shared_mints_and_skip_routers():
    rows = [{"mint": m, "wallet": w, "buys": 1} for m in ("M1", "M2") for w in ("A", "B")] + [{"mint": "M1", "wallet": "C", "buys": 1}]
    c = flow.cohorts(rows)
    assert c["pairs"] == [{"a": "A", "b": "B", "shared_mints": 2}]
    rows += [{"mint": f"X{i}", "wallet": "A", "buys": 1} for i in range(50)]
    assert flow.cohorts(rows)["pairs"] == []  # A looks like a router now


def test_fetch_events_with_fake_rpc():
    async def rpc(method, params):
        if method == "getSignaturesForAddress":
            return [{"signature": "s1"}, {"signature": "s2", "err": {"x": 1}}, {"signature": "s3"}]
        return tx("W" + params[0], "M", 0, 1)
    out = asyncio.run(flow.fetch_events(rpc, "pool", "M"))
    assert [e["wallet"] for e in out] == ["Ws1", "Ws3"]


def test_migration_008_applies(tmp_path):
    db.init(str(tmp_path))
    db.db().execute("INSERT INTO pool_flow_wallets(mint,wallet,buys,sells,updated_at) VALUES ('M','A',1,0,'t')")


def test_router_tx_side_inferred_from_pool():
    def routed(buy):
        pre, post = (100, 90) if buy else (100, 110)
        mk = lambda o, v: {"owner": o, "mint": "M", "uiTokenAmount": {"uiAmount": v}}
        return {"slot": 5, "transaction": {"message": {"accountKeys": [{"pubkey": "BOT"}]}},
                "meta": {"err": None, "preTokenBalances": [mk("POOL", pre), mk("MID", 0)], "postTokenBalances": [mk("POOL", post), mk("MID", 0)]}}
    assert flow.classify_tx(routed(True), "M")is None            # no pool info: nothing invented
    assert flow.classify_tx(routed(True), "M", {"POOL"})["side"] == "buy"
    assert flow.classify_tx(routed(False), "M", {"POOL"})["side"] == "sell"
    assert flow.classify_tx(routed(True), "M", {"POOL"})["inferred"] is True


def _snap(minute, buyers):
    return {"ts": f"2026-12-06T10:{minute:02d}:00+00:00", "buyers": buyers, "sellers": []}


def test_inflow_dynamics_unknown_with_few_snapshots():
    r = flow.inflow_dynamics([_snap(0, ["a"]), _snap(10, ["a", "b"])])
    assert r["trend"] == "UNKNOWN" and r["snapshots"] == 2
    assert flow.inflow_dynamics([])["trend"] == "UNKNOWN"


def test_inflow_dynamics_trends():
    acc = flow.inflow_dynamics([_snap(0, ["a"]), _snap(10, ["a", "b"]), _snap(20, ["a", "b", "c", "d", "e"])])
    assert acc["trend"] == "ACCELERATING" and acc["intervals"][1]["new_buyers"] == 3
    fade = flow.inflow_dynamics([_snap(0, ["a"]), _snap(10, list("abcde")), _snap(20, list("abcdef"))])
    assert fade["trend"] == "FADING"
    stalled = flow.inflow_dynamics([_snap(0, ["a"]), _snap(10, ["a"]), _snap(20, ["a"])])
    assert stalled["trend"] == "STALLED"
    steady = flow.inflow_dynamics([_snap(0, ["a"]), _snap(10, ["a", "b"]), _snap(20, ["a", "b", "c"])])
    assert steady["trend"] == "STEADY"
    assert steady["intervals"][1]["returning_buyers"] == 2


def test_inflow_dynamics_ignores_too_short_gaps():
    r = flow.inflow_dynamics([_snap(0, ["a"]), _snap(1, ["a", "b"]), _snap(2, ["a", "b", "c"])])
    assert r["trend"] == "UNKNOWN" and "короче" in r["note"]


def test_flow_snapshot_stores_and_trims(tmp_path):
    import main
    main.db.init(str(tmp_path))
    ev = lambda w: [{"wallet": w, "side": "buy"}]
    for i in range(35):
        d = main.flow_snapshot("MINT", ev(f"w{i}"), keep=30)
    with main.db._lock:
        n = main.db.db().execute("SELECT COUNT(*) FROM flow_snapshots WHERE mint='MINT'").fetchone()[0]
    assert n == 30 and d["snapshots"] == 30
