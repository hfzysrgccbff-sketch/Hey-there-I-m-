import asyncio
import pytest
import wallet_intel as wi


def ev(side, amt, price, ts, mint="M"):
    return {"mint": mint, "side": side, "amount": amt, "price": price, "ts": ts}


def test_fifo_avg_entry_and_realized():
    r = wi.build([ev("buy", 100, 1.0, "1"), ev("buy", 100, 3.0, "2"), ev("sell", 150, 4.0, "3")], {"M": 5.0})
    p = r["positions"][0]
    assert p["status"] == "OPEN" and p["open_qty"] == 50
    assert p["avg_entry"] == 3.0                      # остался лот по 3.0
    assert p["realized_usd"] == pytest.approx(100 * 3 + 50 * 1)
    assert p["unrealized_usd"] == pytest.approx(50 * 2)
    assert r["unrealized_usd"] == pytest.approx(100)


def test_missing_price_never_faked():
    r = wi.build([ev("buy", 10, None, "1"), ev("sell", 5, 2.0, "2")], {"M": 3.0})
    p = r["positions"][0]
    assert p["avg_entry"] is None and p["realized_usd"] is None and p["unrealized_usd"] is None
    assert p["bought_usd"] is None


def test_no_current_price_no_unrealized_and_closed():
    r = wi.build([ev("buy", 10, 1.0, "1", "A"), ev("buy", 10, 1.0, "1", "B"), ev("sell", 10, 2.0, "2", "B")])
    by = {p["mint"]: p for p in r["positions"]}
    assert by["A"]["unrealized_usd"] is None and by["A"]["status"] == "OPEN"
    assert by["B"]["status"] == "CLOSED" and by["B"]["realized_usd"] == 10
    assert r["unrealized_usd"] is None and r["realized_usd"] == 10


def test_invalid_events_skipped():
    r = wi.build([ev("hold", 1, 1, "1"), ev("buy", 0, 1, "2"), {"side": "buy", "amount": 1}])
    assert r["positions"] == []


@pytest.fixture
def app_env(monkeypatch, tmp_path):
    monkeypatch.setenv("BOT_TOKEN", "1:AAFakeTokenFakeTokenFakeTokenFakeTok")
    monkeypatch.setenv("OWNER_CHAT_ID", "42")
    import db
    old = (db._conn, db._path)
    db.init(str(tmp_path / "t.db")) if hasattr(db, "init") else None
    yield
    db._conn, db._path = old


def test_payload_and_ai_modes(app_env, monkeypatch):
    import main, db
    W = "9" * 44
    monkeypatch.setattr(main, "OWNER_CHAT_ID", 42, raising=False)
    monkeypatch.setattr(main, "is_owner", lambda uid: True)
    monkeypatch.setattr(main, "wallets_of", lambda uid: {W: "Whale"})
    con = db.db()
    con.execute("INSERT INTO scan_feed (mint,name,symbol,first_seen,last_seen,price) VALUES ('MintA','A','AAA','x','y',4.0)")
    for side, amt, px, sig in (("buy", 100, 1.0, "s1"), ("sell", 40, 2.0, "s2")):
        con.execute("INSERT INTO smart_events (wallet,mint,side,amount,price,sig,ts) VALUES (?,?,?,?,?,?,?)",
                    (W, "MintA", side, amt, px, sig, __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()[:-6] + ("0" if side == "buy" else "1") + "+00:00"))
    con.commit()
    out = main.wallet_intel_payload(42, W)
    p = out["positions"][0]
    assert p["avg_entry"] == 1.0 and p["open_qty"] == 60 and p["symbol"] == "AAA"
    assert p["realized_usd"] == pytest.approx(40) and p["unrealized_usd"] == pytest.approx(180)
    assert out["trades"][0]["side"] == "sell"
    assert main.wallet_intel_payload(42, "8" * 44)["error"]

    class Req(dict):
        method = "POST"
        query = {}
        def __init__(self, body):
            super().__init__(uid=42)
            self.b = body
        async def json(self):
            return self.b
    monkeypatch.setattr(main.llm, "enabled", lambda: False)
    r = asyncio.run(main.api_ai(Req({"mode": "wallet", "addr": W})))
    import json
    d = json.loads(r.body)
    assert d["facts"]["wallet"]["positions"][0]["mint"] == "MintA" and d["sources"] and d["generated_at"]
    d = json.loads(asyncio.run(main.api_ai(Req({"mode": "compare", "mints": ["x"]}))).body)
    assert "error" in d
    d = json.loads(asyncio.run(main.api_ai(Req({"mode": "social"}))).body)
    assert "X-постов" in d["error"]
    d = json.loads(asyncio.run(main.api_ai(Req({"mode": "bogus"}))).body)
    assert "mode" in d["error"]
    d = json.loads(asyncio.run(main.api_ai(Req({"mode": "market"}))).body)
    assert d["facts"]["smart_money_24h"]["events"] == 2


def test_min_usd_setting_registered():
    import main
    assert "SMART_MIN_USD" in main.PER_USER_KEYS and "SMART_MIN_USD" in main.USER_DEFAULTS
