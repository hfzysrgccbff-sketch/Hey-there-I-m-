import asyncio, json, pytest
import pnl_card


def test_card_renders_all_tiers():
    for pct in (-60, 5, 150, 900, 5000, 20000):
        img = pnl_card.render("Test Coin", "TST", pct, "cat", "Called at $10K", "1h 2m", None, pct / 2)
        assert img[:3] == b"\xff\xd8\xff" and len(img) > 5000


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "1:AAFakeTokenFakeTokenFakeTokenFakeTok")
    monkeypatch.setenv("OWNER_CHAT_ID", "42")
    import main
    monkeypatch.setattr(main, "is_owner", lambda u: True)
    monkeypatch.setattr(main, "_PNL_CARD_LAST", {})
    return main


class Req(dict):
    method = "GET"

    def __init__(self, query):
        super().__init__(uid=42)
        self.query = query


M = "So11111111111111111111111111111111111111112"


def test_list_and_paper_card(env, monkeypatch):
    main = env
    trade = {"mint": M, "name": "Tok", "symbol": "TK", "entry": 1.0, "last": 2.0, "max_pct": 150, "found_at": "2026-01-01T00:00:00+00:00",
             "paper": {"status": "closed", "pnl_pct": 42.0, "pnl_usd": 4.2, "opened": "2026-01-01T00:00:00+00:00", "closed": "2026-01-01T01:00:00+00:00"}}
    monkeypatch.setattr(main, "TRADES", [trade])
    monkeypatch.setattr(main, "WATCH", {})
    d = json.loads(asyncio.run(main.api_pnl_cards(Req({}))).body)
    kinds = {c["kind"] for c in d["cards"]}
    assert kinds == {"call", "paper"}
    call = next(c for c in d["cards"] if c["kind"] == "call")
    assert call["now_pct"] == 100.0 and call["peak_pct"] == 150.0
    r = asyncio.run(main.api_pnl_card(Req({"mint": M, "kind": "paper"})))
    assert r.content_type == "image/jpeg" and r.body[:3] == b"\xff\xd8\xff"


def test_card_errors_and_rate_limit(env, monkeypatch):
    main = env
    monkeypatch.setattr(main, "TRADES", [])
    assert asyncio.run(main.api_pnl_card(Req({"mint": "bad"}))).status == 400
    assert asyncio.run(main.api_pnl_card(Req({"mint": M, "kind": "paper"}))).status == 404
    assert asyncio.run(main.api_pnl_card(Req({"mint": M, "kind": "paper"}))).status == 429
