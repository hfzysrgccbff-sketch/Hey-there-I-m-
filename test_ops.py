import sqlite3
import ops

def conn():
    c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE scan_feed(mint, protocols, last_seen, verdict)")
    return c

def test_protocol_stats_counts_and_status():
    from datetime import datetime, timezone
    c = conn(); now = datetime.now(timezone.utc).isoformat()
    c.execute("INSERT INTO scan_feed VALUES('a','PUMP',?, 'SIGNAL')", (now,))
    c.execute("INSERT INTO scan_feed VALUES('b','PUMP,ORCA','2020-01-01T00:00:00+00:00','NEW')")
    defs = [("PUMP", "Pump", ()), ("ORCA", "Orca", ()), ("BONK", "Bonk", ())]
    r = {x["key"]: x for x in ops.protocol_stats(c, defs, {"PROTO_PUMP": True, "PROTO_ORCA": True})}
    assert r["PUMP"]["found"] == 2 and r["PUMP"]["active"] == 1 and r["PUMP"]["signals"] == 1 and r["PUMP"]["status"] == "ACTIVE"
    assert r["ORCA"]["status"] == "IDLE"
    assert r["BONK"]["status"] == "DISABLED" and r["BONK"]["found"] == 0

def test_ai_messages_grounded():
    m = ops.ai_messages("why?", {"x": 1})
    assert "ТОЛЬКО" in m[0]["content"] and '"x": 1' in m[1]["content"]

def test_data_quality_latency_percentiles():
    import intel2
    dq = intel2.DataQuality()
    for i in range(20):
        dq.record("x", True, 0.1 * (i + 1), 200)
    s = dq.source("x")
    assert s["max"] == 2.0 and s["p95"] >= 1.9 and s["last_status"] == 200

def test_probe_rpc_without_config():
    import asyncio, os
    os.environ.update(BOT_TOKEN="1:AAFakeFakeFakeFakeFakeFakeFakeFakeFake", OWNER_CHAT_ID="42")
    import main
    old, main.SOLANA_RPC_URL = main.SOLANA_RPC_URL, ""
    try:
        r = asyncio.run(main.probe_rpc())
    finally:
        main.SOLANA_RPC_URL = old
    assert r["ok"] is False and "RPC не настроен" in r["error"]
