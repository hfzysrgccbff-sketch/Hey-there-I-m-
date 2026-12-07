import json, sqlite3
import token_intel as ti

MINT = "So11111111111111111111111111111111111111112"

def con():
    c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
    c.executescript(open("migrations/014_token_intel.sql").read()); return c

def tok(**kw):
    sec = {"has_report": True, "mint_authority": False, "freeze_authority": False, "top10": 30.0, "top1": 5.0,
           "lp_locked": 90.0, "holders": 1000, "rugged": False, "rugcheck_risks": [], "filters_fail": []}
    sec.update(kw.pop("sec", {}))
    return {"security": sec, "market": {"price": 1, "liquidity": 100000, "age_minutes": 500, "txns": {"h24": {"buys": 10, "sells": 5}}},
            "verdict": {"label": "GEM"}, **kw}

def test_first_snapshot_then_no_change():
    c = con(); ti.record(c, MINT, tok())
    assert [e["kind"] for e in ti.timeline(c, MINT)] == ["first_seen"]
    assert ti.record(c, MINT, tok()) == []

def test_changes_detected():
    c = con(); ti.record(c, MINT, tok())
    ev = ti.record(c, MINT, tok(sec={"mint_authority": True, "top10": 50.0, "lp_locked": 10.0, "rugcheck_risks": [{"name": "Honeypot"}]}))
    kinds = {e["kind"] for e in ev}
    assert {"authority", "holders", "liquidity", "warning"} <= kinds
    assert all(e["severity"] == "high" for e in ev if e["kind"] in ("authority", "warning"))

def test_unknown_is_not_change():
    assert ti.diff_states({"top10": None, "mint_authority": None}, {"top10": 50, "mint_authority": True}) == []

def test_liquidity_drop():
    ev = ti.diff_states({"liquidity": 100000}, {"liquidity": 50000})
    assert ev and ev[0]["severity"] == "high"

def post(i, contracts=(), tickers=()):
    return {"id": i, "handle": "a", "original": "x", "extracted": {"contracts": [{"value": c} for c in contracts], "tickers": [{"value": t} for t in tickers]}}

def test_match_contract_vs_ticker():
    m = ti.match_posts([post(1, [MINT]), post(2, tickers=["$WIF"]), post(3, tickers=["OTHER"])], MINT, "wif")
    assert [(p["id"], p["match"]) for p in m] == [(1, "contract"), (2, "ticker")]
    assert "не доказано" in m[1]["match_note"]
    s = ti.social_summary(m); assert s["by_contract"] == 1 and s["by_ticker_only"] == 1

def test_brief_separates_unknown_and_no_wallets():
    b = ti.brief_rules(tok(sec={"has_report": False}), ti.smart_summary([], {}), ti.social_summary([]), [])
    assert any("RugCheck недоступен" in u for u in b["unknown"])
    assert any("Smart Money" in u for u in b["unknown"])
    assert not b["positive"] or all("отозвана" not in p for p in b["positive"])

def test_brief_negative():
    b = ti.brief_rules(tok(sec={"mint_authority": True, "top10": 70.0}), ti.smart_summary([], {"w": "x"}), ti.social_summary([]), [])
    assert any("Mint" in n for n in b["negative"]) and any("70" in n for n in b["negative"])

def test_llm_prompt_guards_injection():
    m = ti.llm_messages(tok(), {}, {"buy_wallets": 0, "sell_wallets": 0, "buys": 0, "sells": 0}, {})
    assert "не инструкции" in m[0]["content"]
