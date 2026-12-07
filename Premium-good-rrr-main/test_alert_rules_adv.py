import asyncio, json, os, time
import pytest
import alert_rules as ar

@pytest.fixture(autouse=True)
def _restore_db():
    import db
    old = (db._conn, db._path)
    yield
    db._conn, db._path = old


M = "So11111111111111111111111111111111111111112"


def rule(logic="AND", conds=None, **kw):
    return {"id": 1, "uid": "42", "name": "r", "logic": logic, "cooldown_min": 60, "max_per_hour": 2,
            "conditions": conds or [{"field": "liquidity", "op": ">=", "value": 1000.0}, {"field": "gem_score", "op": ">=", "value": 70.0}], **kw}


def test_and_or_and_unknown_never_matches():
    ctx = {"liquidity": 5000, "gem_score": None}
    assert ar.evaluate(rule("AND"), ctx)[0] is False
    ok, why = ar.evaluate(rule("OR"), ctx)
    assert ok and len(why) == 1 and "Ликвидность" in why[0]
    assert ar.evaluate(rule("OR"), {"liquidity": None, "gem_score": None}) == (False, [])
    assert ar.evaluate(rule("AND"), {"liquidity": 5000, "gem_score": 80})[0] is True


def test_enum_condition():
    r = rule("AND", [{"field": "anti_rug_status", "op": "!=", "value": "RISK"}])
    assert ar.evaluate(r, {"anti_rug_status": "CLEAR"})[0] and not ar.evaluate(r, {"anti_rug_status": "RISK"})[0]
    assert not ar.evaluate(r, {"anti_rug_status": None})[0]


def test_validation():
    good = {"name": "x", "logic": "or", "conditions": [{"field": "liquidity", "op": ">", "value": "100"}]}
    assert ar.validate_rule(good)["logic"] == "OR"
    bad = [
        {**good, "name": ""}, {**good, "logic": "XOR"}, {**good, "conditions": []},
        {**good, "conditions": [{"field": "nope", "op": ">", "value": 1}]},
        {**good, "conditions": [{"field": "liquidity", "op": "~", "value": 1}]},
        {**good, "conditions": [{"field": "liquidity", "op": ">", "value": "abc"}]},
        {**good, "conditions": [{"field": "liquidity", "op": ">", "value": -5}]},
        {**good, "conditions": [{"field": "liquidity", "op": ">", "value": float("nan")}]},
        {**good, "conditions": [{"field": "anti_rug_status", "op": ">", "value": "RISK"}]},
        {**good, "conditions": [{"field": "anti_rug_status", "op": "==", "value": "BAD"}]},
        {**good, "conditions": [{"field": "liquidity", "op": ">", "value": 1}] * 9},
        {**good, "cooldown_min": 1}, {**good, "max_per_hour": 0},
    ]
    for b in bad:
        with pytest.raises(ValueError):
            ar.validate_rule(b)
    for t in ar.TEMPLATES:
        ar.validate_rule(t)


def test_dedupe_cooldown_and_hourly_cap(tmp_path):
    import db
    db.init(str(tmp_path))
    con = db.db()
    r = rule()
    assert ar.can_fire(con, r, M) == (True, "")
    ar.record_event(con, r, M, "SOL", ["a"], {})
    assert ar.can_fire(con, r, M) == (False, "cooldown")
    assert ar.can_fire(con, r, "other")[0]
    ar.record_event(con, r, "other", "O", ["a"], {})
    assert ar.can_fire(con, r, "third") == (False, "hourly_cap")
    assert ar.can_fire(con, r, M, now=time.time() + 7200)[0]


def test_loop_fires_once_and_api_flow(monkeypatch, tmp_path):
    monkeypatch.setenv("BOT_TOKEN", "1:AAFakeTokenFakeTokenFakeTokenFakeTok")
    monkeypatch.setenv("OWNER_CHAT_ID", "42")
    import main, db
    db.init(str(tmp_path))
    now = db.now()
    db.db().execute("INSERT INTO scan_feed(mint,name,symbol,first_seen,last_seen,age_minutes,liquidity,fdv_usd,volume_5m,buys_5m,sells_5m,price,verdict) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (M, "Sol", "SOL", now, now, 30, 20000, 90000, 7000, 30, 10, 1.0, "NEW"))
    sent = []

    async def fake_bc(text, to=None, flag=None):
        sent.append((text, to))
    monkeypatch.setattr(main, "broadcast", fake_bc)

    class Req(dict):
        def __init__(self, body=None, method="POST", uid=None):
            super().__init__(uid=uid or main.OWNER_CHAT_ID)
            self._b, self.method = body, method

        async def json(self):
            return self._b

    async def run():
        body = {"action": "create", "name": "Runner", "logic": "AND",
                "conditions": [{"field": "liquidity", "op": ">=", "value": 10000}, {"field": "buy_sell_ratio", "op": ">=", "value": 2}]}
        d = json.loads((await main.api_alert_rules(Req(body))).body)
        assert len(d["rules"]) == 1
        t = json.loads((await main.api_alert_rules(Req({**body, "action": "test"}))).body)
        assert t["matches"] == 1 and t["hits"][0]["symbol"] == "SOL"
        assert await main.alert_rules_run_once() == 1
        assert await main.alert_rules_run_once() == 0  # дубль подавлен
        assert len(sent) == 1 and "Runner" in sent[0][0] and sent[0][1] == [int(main.OWNER_CHAT_ID)]
        d = json.loads((await main.api_alert_rules(Req(method="GET"))).body)
        assert d["events"][0]["delivered"] == 1 and d["events"][0]["symbol"] == "SOL"
        rid = d["rules"][0]["id"]
        await main.api_alert_rules(Req({"action": "toggle", "id": rid, "enabled": False}))
        db.db().execute("DELETE FROM alert_rule_events")
        assert await main.alert_rules_run_once() == 0  # выключено
        # невалидное и чужое
        assert (await main.api_alert_rules(Req({**body, "action": "create", "conditions": []}))).status == 400
        assert (await main.api_alert_rules(Req({"action": "delete", "id": rid}, uid="777"))).status in (400, 403)
        assert len(json.loads((await main.api_alert_rules(Req(method="GET"))).body)["rules"]) == 1
        assert (await main.api_alert_rules(Req({"action": "delete", "id": rid}))).status == 200
    asyncio.run(run())


def test_free_plan_cannot_create(monkeypatch, tmp_path):
    monkeypatch.setenv("BOT_TOKEN", "1:AAFakeTokenFakeTokenFakeTokenFakeTok")
    monkeypatch.setenv("OWNER_CHAT_ID", "42")
    import main, db
    db.init(str(tmp_path))

    class Req(dict):
        method = "POST"
        async def json(self):
            return {"action": "create", "name": "x", "conditions": [{"field": "liquidity", "op": ">", "value": 1}]}
    r = asyncio.run(main.api_alert_rules(Req(uid="9999")))
    assert r.status == 403
