import asyncio
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("BOT_TOKEN", "x")
os.environ.setdefault("OWNER_CHAT_ID", "1")
import main as m


def run(c):
    return asyncio.run(c)


def _trade(**kw):
    t = {"mint": "M", "name": "N", "symbol": "SYM", "entry": 1.0, "url": "u", "found_at": datetime.now(timezone.utc).isoformat(),
         "status": "closed", "hits": [], "creator": "CREATORADDR123456", "max_pct": 120.0, "recipients": ["1"],
         "u": {"1": {"hits": [], "closed": "SL", "exit_pct": -20.0}}, "exit_pct": -20.0}
    t.update(kw)
    return t


def test_top_devs_and_report(monkeypatch):
    monkeypatch.setattr(m, "TRADES", [_trade(), _trade(creator="OTHERCREATOR9999", max_pct=10.0, found_at=(datetime.now(timezone.utc) - timedelta(days=3)).isoformat())])
    rows = m.top_devs(24)
    assert len(rows) == 1 and rows[0]["tp1"] == 1 and rows[0]["tokens"] == 1
    assert len(m.top_devs(None)) == 2
    assert "Топ девов" in m.top_devs_text("24h")
    now = datetime.now(timezone.utc)
    txt = m.report_text("1", now - timedelta(days=1), now + timedelta(minutes=1), "Отчёт")
    assert "Сигналов: 1" in txt


def test_smart_wallet_holder_alerts_respect_setting(monkeypatch):
    sent = []

    async def fake_broadcast(text, to=None, flag=None):
        sent.append(text)

    async def fake_report(mint, fresh=False):
        return {"creatorBalance": 100}
    tr = {"recipients": ["1"], "creator_balance": 100, "u": {}}
    monkeypatch.setattr(m, "broadcast", fake_broadcast)
    monkeypatch.setattr(m, "rug_report", fake_report)
    monkeypatch.setattr(m, "save_trades", lambda: None)
    monkeypatch.setattr(m, "wallets_of", lambda uid: {"addr": "Whale"})
    monkeypatch.setattr(m, "holder_pcts", lambda report, W: {"Whale": 5.0})
    monkeypatch.setattr(m, "wallet_state", lambda tr, uid: {})
    monkeypatch.setattr(m, "set_wallet_state", lambda tr, uid, now: None)
    monkeypatch.setitem(m.tracked, "M", {"name": "N", "symbol": "S", "url": "u", "trade": tr})
    monkeypatch.setattr(m, "SMART_TRACK_TX", False)
    run(m.wallet_watch_pass())
    assert not sent
    monkeypatch.setattr(m, "SMART_TRACK_TX", True)
    run(m.wallet_watch_pass())
    assert any("Whale" in x for x in sent)


def test_copy_trade_opens_once(monkeypatch):
    sent = []

    async def fake_broadcast(text, to=None, flag=None):
        sent.append(to)

    async def noflush():
        return []
    monkeypatch.setattr(m, "broadcast", fake_broadcast)
    monkeypatch.setattr(m, "paper_flush", noflush)
    monkeypatch.setattr(m, "save_trades", lambda: None)
    monkeypatch.setattr(m, "TRADES", [])
    monkeypatch.setattr(m, "PAPER_ACCT", m.paper.new_account(1000.0))
    m.tracked.pop("CM", None)
    dex = {"priceUsd": "0.5", "baseToken": {"name": "Copy", "symbol": "CP"}, "liquidity": {"usd": 5000}, "pairAddress": "P"}
    run(m.copy_trade("1", "Whale", "CM", dex))
    run(m.copy_trade("1", "Whale", "CM", dex))
    assert len(m.TRADES) == 1 and m.TRADES[0]["copy"] == "Whale" and len(sent) == 1
    m.tracked.pop("CM", None)
