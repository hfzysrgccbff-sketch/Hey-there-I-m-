import os
os.environ.setdefault("BOT_TOKEN", "x")
os.environ.setdefault("OWNER_CHAT_ID", "1")
import asyncio, json
import pytest
import db, main


class Req(dict):
    def __init__(self, q=None, uid="1"):
        super().__init__(uid=uid)
        self.query = q or {}


@pytest.fixture(autouse=True)
def _db(tmp_path):
    old = (db._conn, db._path)
    db.init(str(tmp_path))
    yield
    db._conn, db._path = old


def call(q=None):
    r = asyncio.run(main.api_home(Req(q)))
    return json.loads(r.body)


def test_home_empty_ok():
    assert set(call()) >= {"radar", "events", "kinds", "sources", "ts"}


def test_home_events_and_filter():
    c = db.db()
    c.execute("INSERT INTO alerts_log(ts,kind,mint,text) VALUES('2026-01-01T00:00:00+00:00','GEM','M1','hi')")
    c.execute("INSERT INTO risk_events(mint,kind,severity,text,ts) VALUES('M1','authority','high','x','2026-01-02T00:00:00+00:00')")
    assert {e["kind"] for e in call()["events"]} >= {"GEM", "RISK"}
    assert {e["kind"] for e in call({"kind": "RISK"})["events"]} == {"RISK"}


def test_scan_feed_has_smart_buys():
    c = db.db()
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    c.execute("INSERT INTO scan_feed(mint,name,symbol,url,first_seen,last_seen,age_minutes,liquidity,fdv_usd,volume_5m,buys_5m,sells_5m,price,protocols,verdict) VALUES('MX','n','s','u',?,?,5,1,1,1,1,1,1,'p','NEW')", (now, now))
    c.execute("INSERT INTO smart_events(wallet,mint,side,amount,ts) VALUES('w','MX','buy',10,?)", (now,))
    rows = main.scan_feed_payload(10)
    assert rows[0]["mint"] == "MX" and rows[0]["smart_buys_24h"] == 1
