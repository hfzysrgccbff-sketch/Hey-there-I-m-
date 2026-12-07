"""End-to-end through main.py: HTTP API + Telegram handlers, real settings storage, real scan event hooks."""
import asyncio, json
from datetime import datetime, timezone
import pytest
from aiohttp.test_utils import TestClient, TestServer
from aiohttp import web


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("BOT_TOKEN", "1:AAFakeTokenFakeTokenFakeTokenFakeTok")
    monkeypatch.setenv("OWNER_CHAT_ID", "42")
    import db, main
    old = (db._conn, db._path)
    db.init(str(tmp_path))
    monkeypatch.setattr(main, "OWNER_CHAT_ID", "42")
    monkeypatch.setattr(main, "save_settings", lambda: None)
    monkeypatch.setattr(main, "bot", None)
    monkeypatch.setattr(main, "verify_init_data", lambda *a, **k: ("owner", "42"))
    yield main, db
    db._conn, db._path = old


def seed(main, db, n=12):
    c = db.db(); now = datetime.now(timezone.utc).isoformat()
    mode = main.scan_cfg("42")["_MODE"]
    for i in range(n):
        m = f"T{i}"
        c.execute("INSERT INTO scan_diagnostics(ts,mint,reason,mode,kind) VALUES(?,?,?,?,'REJECTED')", (now, m, "LIQUIDITY_OR_VOLUME", mode))
        c.execute("INSERT INTO scan_rejections(mint,name,symbol,reason,first_seen,last_seen,reject_price,current_price,peak_price,liquidity,age_minutes,fdv_usd,rejection_count) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1)",
                  (m, "n", "s", "x", now, now, 1.0, 1.8 if i < 4 else .9, 2.5 if i < 4 else 1.1, 1, 1, 1))
    return mode


def test_http_flow_apply_edit_rollback_and_safety(env):
    main, db = env
    mode = seed(main, db)
    main.MIN_LIQUIDITY_USD = 2000; main.MIN_VOLUME_5M_USD = 500; main.MAX_RISK_SCORE = 85

    async def run():
        app = web.Application(middlewares=[main.auth_middleware])
        app.add_routes([web.get("/api/adaptive", main.api_adaptive_ai), web.post("/api/adaptive", main.api_adaptive_ai)])
        async with TestClient(TestServer(app)) as cl:
            r = await cl.post("/api/adaptive", json={"action": "propose", "mode": mode}); j = await r.json()
            p = next(x for x in j["proposals"] if x["status"] == "PENDING")
            assert main.MIN_LIQUIDITY_USD == 2000                       # proposing changes nothing
            assert set(p["changes"]) == {"MIN_LIQUIDITY_USD", "MIN_VOLUME_5M_USD"}
            bad = await cl.post("/api/adaptive", json={"action": "apply", "id": p["id"], "keys": ["MIN_LIQUIDITY_USD"], "overrides": {"MIN_LIQUIDITY_USD": 5}})
            assert bad.status == 400 and main.MIN_LIQUIDITY_USD == 2000  # invalid value: nothing written
            r = await cl.post("/api/adaptive", json={"action": "apply", "id": p["id"], "keys": ["MIN_LIQUIDITY_USD"], "overrides": {"MIN_LIQUIDITY_USD": 1700}})
            assert r.status == 200 and main.MIN_LIQUIDITY_USD == 1700
            assert main.MIN_VOLUME_5M_USD == 500 and main.MAX_RISK_SCORE == 85   # unselected / protection untouched
            main.MAX_RISK_SCORE = 70                                              # later unrelated change
            r = await cl.post("/api/adaptive", json={"action": "rollback", "id": p["id"]}); j = await r.json()
            assert main.MIN_LIQUIDITY_USD == 2000 and main.MAX_RISK_SCORE == 70
            assert [h["action"] for h in j["history"]][:2] == ["ROLLBACK", "APPLIED"]
            g = await (await cl.get("/api/adaptive")).json()
            assert set(g["stats"]) == {"runner", "classic"} and set(g["stats"][mode]) == {"20", "60", "1440"}
            assert g["stats"][mode]["1440"]["rejected"] == 12
    asyncio.run(run())


def test_apply_failure_in_storage_rolls_back(env, monkeypatch):
    main, db = env
    mode = seed(main, db)
    main.MIN_LIQUIDITY_USD = 2000; main.MIN_VOLUME_5M_USD = 500
    calls = {"n": 0}
    def flaky_save():
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("disk full")
    monkeypatch.setattr(main, "save_settings", flaky_save)
    import adaptive_ai
    p = adaptive_ai.propose(db.db(), mode, main.ai_settings("42"), [], main.SETTING_SPECS)
    res = main.ai_apply(p["id"], "42")
    assert not res["ok"] and res["rolled_back"]
    assert main.MIN_LIQUIDITY_USD == 2000 and main.MIN_VOLUME_5M_USD == 500


class FakeMsg:
    def __init__(self, text, chat=42):
        self.text, self.sent = text, []
        self.chat = type("C", (), {"id": chat})()
    async def answer(self, text, **kw): self.sent.append((text, kw))
    async def edit_text(self, text, **kw): self.sent.append((text, kw))

class FakeQuery:
    def __init__(self, data, msg): self.data, self.message, self.answers = data, msg, []
    async def answer(self, text="", **kw): self.answers.append(text)


def test_telegram_flow(env):
    main, db = env
    mode = seed(main, db)
    main.MIN_LIQUIDITY_USD = 2000; main.MIN_VOLUME_5M_USD = 500
    async def run():
        m = FakeMsg(f"/aiadvice {mode}")
        await main.aiadvice_command(m)
        text, kw = m.sent[0]
        assert "MIN_LIQUIDITY_USD" in text and "2000" in text and "1600" in text and "потенциал" in text
        assert main.MIN_LIQUIDITY_USD == 2000
        pid = db.db().execute("SELECT id FROM ai_proposals WHERE status='PENDING'").fetchone()[0]
        # toggle off the volume parameter, edit liquidity manually, apply selected
        q = FakeQuery(f"aiprop:{pid}:t:1", FakeMsg("x")); await main.aiprop_callback(q)
        e = FakeMsg(f"/aiedit {pid} min_liquidity_usd 1750"); await main.aiedit_command(e)
        bad = FakeMsg(f"/aiedit {pid} MAX_RISK_SCORE 99"); await main.aiedit_command(bad)
        assert "⚠️" in bad.sent[0][0]
        q = FakeQuery(f"aiprop:{pid}:a", FakeMsg("x")); await main.aiprop_callback(q)
        assert main.MIN_LIQUIDITY_USD == 1750 and main.MIN_VOLUME_5M_USD == 500
        assert "применены" in q.message.sent[0][0]
        h = FakeMsg("/aihistory"); await main.aihistory_command(h)
        assert "APPLIED" in h.sent[0][0]
        rb = FakeMsg(f"/airollback {pid}"); await main.airollback_command(rb)
        assert main.MIN_LIQUIDITY_USD == 2000
        # non-owner cannot act
        o = FakeMsg("/aiadvice", chat=7); await main.aiadvice_command(o); assert not o.sent
        # reject path changes nothing
        m2 = FakeMsg(f"/aiadvice {mode}"); await main.aiadvice_command(m2)
        pid2 = db.db().execute("SELECT id FROM ai_proposals WHERE status='PENDING'").fetchone()[0]
        q = FakeQuery(f"aiprop:{pid2}:r", FakeMsg("x")); await main.aiprop_callback(q)
        assert main.MIN_LIQUIDITY_USD == 2000 and "отклонено" in q.message.sent[0][0]
    asyncio.run(run())


def test_age_unknown_is_retried_not_rejected(env, monkeypatch):
    main, db = env
    pool = {"id": "solana_P1", "attributes": {"address": "P1", "pool_created_at": None, "reserve_in_usd": "5000",
            "volume_usd": {"m5": "900"}, "transactions": {"m5": {"buys": 20, "sells": 5}}, "fdv_usd": "50000",
            "base_token_price_usd": "0.001"}, "relationships": {"base_token": {"data": {"id": "solana_" + "M" * 44}}}}
    inc = {"solana_" + "M" * 44: {"attributes": {"name": "N", "symbol": "S"}}}
    async def run():
        await main.inspect_pool(pool, inc)
        assert "solana_P1" not in main.seen_pool_ids                   # not final: retry later
        assert db.db().execute("SELECT COUNT(*) FROM scan_diagnostics WHERE kind='RETRY'").fetchone()[0] == 1
        assert db.db().execute("SELECT COUNT(*) FROM scan_diagnostics WHERE kind='REJECTED'").fetchone()[0] == 0
        for _ in range(main.AGE_RETRY_MAX):                            # exhaust retries
            main.AGE_NEXT_TRY.clear()
            await main.inspect_pool(pool, inc)
        row = db.db().execute("SELECT reason FROM scan_diagnostics WHERE kind='REJECTED'").fetchone()
        assert row and row[0] == "AGE_UNKNOWN" and "solana_P1" in main.seen_pool_ids
        assert db.db().execute("SELECT COUNT(*) FROM scan_diagnostics WHERE kind='FOUND'").fetchone()[0] == 1
    asyncio.run(run())
