import pathlib
import live_audit as la

SRC = pathlib.Path(__file__).with_name("main.py").read_text(encoding="utf-8")
TR = pathlib.Path(__file__).with_name("trader.py").read_text(encoding="utf-8")

SAFE = dict(allowed=False, enabled=False, key_configured=False, key_in_env=False, key_in_panel=False,
            encryption_key_set=True, rpc_set=True, owner_set=True, rugcheck_required=True, min_lp_locked_pct=50.0,
            buy_sol=0.05, daily_limit_sol=0.3, max_open=3, slippage_pct=15.0, pending_confirmation=0, backup_ok=True)


def st(r, i):
    return next(x["status"] for x in r["rows"] if x["id"] == i)


def test_safe_default_has_no_fail_and_blocks_live():
    r = la.audit(SAFE)
    assert r["counts"]["FAIL"] == 0 and st(r, "ALLOWED") == "OK"


def test_inconsistent_enabled_without_allowed_fails():
    assert st(la.audit({**SAFE, "enabled": True}), "ENABLED_BLOCKED") == "FAIL"


def test_missing_owner_and_unencrypted_panel_key_fail():
    r = la.audit({**SAFE, "owner_set": False, "key_in_panel": True, "encryption_key_set": False})
    assert st(r, "OWNER") == "FAIL" and st(r, "KEY_ENC") == "FAIL" and r["overall"] == "FAIL"


def test_risky_limits_and_pending_warn():
    r = la.audit({**SAFE, "slippage_pct": 40.0, "daily_limit_sol": 5.0, "pending_confirmation": 2, "backup_ok": False})
    assert {st(r, "SLIPPAGE"), st(r, "DAILY"), st(r, "PENDING"), st(r, "BACKUP")} == {"WARN"}


def test_unknown_values_never_ok():
    r = la.audit({})
    assert st(r, "OWNER") == "FAIL" and st(r, "BACKUP") == "WARN" and st(r, "LP_LOCK") == "WARN"


def test_audit_never_exposes_key_material():
    r = la.audit({**SAFE, "key_configured": True})
    assert "private" not in str(r).lower()


# Source-inspection: these fail when a gap is closed or a protection is removed.
def test_live_buy_has_kill_switch_and_impact_cap():
    live_buy = SRC[SRC.index("async def live_buy("):SRC.index("async def record_exec(")]
    assert 'uset(OWNER_CHAT_ID, "RISK_KILL_SWITCH")' in live_buy
    assert "max_impact_pct=" in live_buy


def test_risk_limits_gap_still_paper_only():
    assert SRC.count("risk.entry_gate(") == 1
    live_buy = SRC[SRC.index("async def live_buy("):SRC.index("async def record_exec(")]
    assert "risk.entry_gate" not in live_buy


def test_impact_row_and_gaps():
    r = la.audit({**SAFE, "max_impact_pct": 10.0})
    assert st(r, "IMPACT") == "OK"
    assert st(la.audit({**SAFE, "max_impact_pct": 50.0}), "IMPACT") == "WARN"
    assert st(la.audit(SAFE), "IMPACT") == "WARN"
    ids = {x["id"] for x in r["rows"]}
    assert "GAP_RISK_GATE" not in ids and "GAP_PRICE_IMPACT" not in ids


def test_runtime_command_renders(tmp_path, monkeypatch):
    import main
    main.db.init(str(tmp_path))
    txt = main.live_audit_text()
    assert "Аудит Live" in txt and "LIVE_TRADING_ALLOWED=false" in txt


def test_trader_buy_impact_cap(monkeypatch):
    import asyncio, trader
    sent = []

    def mk(imp):
        async def q(http, i, o, a, bps):
            d = {"outAmount": "5"}
            if imp is not None:
                d["priceImpactPct"] = imp
            return d
        return q

    async def send(http, rpc, quote, prio):
        sent.append(1)
        return "SIG"
    monkeypatch.setattr(trader, "_send", send)
    for imp, cap, ok in (("0.05", 10.0, True), ("0.25", 10.0, False), (None, 10.0, False), (None, None, True), ("0.25", None, True)):
        monkeypatch.setattr(trader, "_quote", mk(imp))
        sent.clear()
        try:
            asyncio.run(trader.buy(None, None, "M", 0.1, 300, 1, max_impact_pct=cap))
            assert ok and sent
        except RuntimeError:
            assert not ok and not sent


def test_live_buy_blocked_by_kill_switch(tmp_path, monkeypatch):
    import asyncio, main
    main.db.init(str(tmp_path))
    monkeypatch.setattr(main, "live_active", lambda: True)
    monkeypatch.setattr(main, "OWNER_CHAT_ID", "1")
    monkeypatch.setattr(main, "RISK_KILL_SWITCH", True)
    sent, calls = [], []

    async def bc(text, **k):
        sent.append(text)

    async def fake_buy(*a, **k):
        calls.append(1)
        return {}
    monkeypatch.setattr(main, "broadcast", bc)
    monkeypatch.setattr(main.trader, "buy", fake_buy)
    asyncio.run(main.live_buy({"symbol": "X", "mint": "M" * 40}))
    assert not calls and any("аварийная остановка" in t for t in sent)


def test_live_daily_loss_gate():
    import risk
    day = "2026-12-06"
    pos = [{"status": "closed", "pnl_sol": -0.2, "closed_day": day}, {"status": "closed", "pnl_sol": 0.1, "closed_day": "2026-12-05"}]
    assert risk.live_daily_loss_gate(pos, 1.8, 0, day) == (True, "")                # off
    assert risk.live_daily_loss_gate(pos, 1.8, 15, day)[0] is True                  # 0.2/2.0 = 10% < 15%
    assert risk.live_daily_loss_gate(pos, 1.8, 10, day)[0] is False                 # 10% >= 10%
    assert risk.live_daily_loss_gate(pos, None, 10, day)[0] is False                # unknown balance, loss exists
    assert risk.live_daily_loss_gate([], None, 10, day)[0] is True                  # no loss, nothing to check
    assert risk.live_daily_loss_gate([{"status": "closed", "pnl_sol": 0.5, "closed_day": day}], 1, 5, day)[0] is True


def test_live_buy_blocked_by_daily_loss(tmp_path, monkeypatch):
    import asyncio, main
    from datetime import datetime, timezone
    main.db.init(str(tmp_path))
    day = datetime.now(timezone.utc).date().isoformat()
    monkeypatch.setattr(main, "live_active", lambda: True)
    monkeypatch.setattr(main, "OWNER_CHAT_ID", "1")
    monkeypatch.setattr(main, "RISK_DAILY_LOSS_PCT", 5.0)
    monkeypatch.setattr(main, "TRADES", [{"live": {"status": "closed", "pnl_sol": -0.5, "closed_day": day}}])
    sent, calls = [], []

    async def bc(text, **k):
        sent.append(text)

    async def guard(m):
        return ""

    async def bal(r):
        return 1.0

    async def fake_buy(*a, **k):
        calls.append(1)
        return {}
    monkeypatch.setattr(main, "broadcast", bc)
    monkeypatch.setattr(main, "live_rug_guard", guard)

    async def sell_ok(*a, **k):
        return {"ok": True, "status": "SELLABLE", "notes": []}
    monkeypatch.setattr(main.trader, "sellability", sell_ok)
    monkeypatch.setattr(main.trader, "sol_balance", bal)
    monkeypatch.setattr(main.trader, "buy", fake_buy)
    asyncio.run(main.live_buy({"symbol": "X", "mint": "M" * 40}))
    assert not calls and any("дневной лимит убытка Live" in t for t in sent)


def test_live_exposure_gate():
    import risk
    pos = [{"status": "open", "spent_sol": 0.3}, {"status": "pending_confirmation", "spent_sol": 0.1}, {"status": "closed", "spent_sol": 5}]
    g = risk.live_exposure_gate
    assert g(pos, None, 0.1) == (True, "")                                    # all off
    assert g(pos, 0.6, 0.1, max_exposure_pct=60)[0] is True                   # (0.4+0.1)/1.0 = 50%
    assert g(pos, 0.6, 0.1, max_exposure_pct=40)[0] is False
    assert g(pos, 0.6, 0.2, max_position_pct=15)[0] is False                  # 20% of 1.0
    assert g(pos, 0.6, 0.1, max_position_pct=15)[0] is True
    assert g(pos, None, 0.1, max_exposure_pct=50)[0] is False                 # fail-closed
    assert g(pos, 0.6, 0.1, max_trade_risk_pct=1, stop_loss_pct=0)[0] is False  # SL unknown
    assert g(pos, 0.6, 0.1, max_trade_risk_pct=1, stop_loss_pct=20)[0] is False  # 0.1*20% = 2% of capital
    assert g(pos, 0.6, 0.1, max_trade_risk_pct=3, stop_loss_pct=20)[0] is True


def test_live_buy_blocked_by_exposure(tmp_path, monkeypatch):
    import asyncio, main
    main.db.init(str(tmp_path))
    monkeypatch.setattr(main, "live_active", lambda: True)
    monkeypatch.setattr(main, "OWNER_CHAT_ID", "1")
    monkeypatch.setitem(main.LIVE, "buy_sol", 0.2)
    monkeypatch.setattr(main, "TRADES", [{"live": {"status": "open", "spent_sol": 0.5}}])
    orig = main.uset
    monkeypatch.setattr(main, "uset", lambda u, k: 30.0 if k == "RISK_MAX_EXPOSURE_PCT" else orig(u, k))
    sent, calls = [], []

    async def bc(text, **k):
        sent.append(text)

    async def guard(m):
        return ""

    async def bal(r):
        return 0.5

    async def fake_buy(*a, **k):
        calls.append(1)
        return {}
    monkeypatch.setattr(main, "broadcast", bc)
    monkeypatch.setattr(main, "live_rug_guard", guard)

    async def sell_ok(*a, **k):
        return {"ok": True, "status": "SELLABLE", "notes": []}
    monkeypatch.setattr(main.trader, "sellability", sell_ok)
    monkeypatch.setattr(main.trader, "sol_balance", bal)
    monkeypatch.setattr(main.trader, "buy", fake_buy)
    asyncio.run(main.live_buy({"symbol": "X", "mint": "M" * 40}))
    assert not calls and any("экспозиция Live" in t for t in sent)


def test_live_fix_qty0(tmp_path, monkeypatch):
    import asyncio, main
    main.db.init(str(tmp_path))
    monkeypatch.setattr(main, "save_trades", lambda: None)
    for actual, want, src in ((900.0, 900, "fill"), (None, 1000, "quote")):
        async def fa(rpc, sig, mint, side, _a=actual):
            return _a
        monkeypatch.setattr(main.trader, "fetch_actual", fa)
        t = {"live": {"status": "open", "qty0": 1000, "tp_done": []}}
        asyncio.run(main.live_fix_qty0(t, {"sig": "S"}, "M"))
        assert t["live"]["qty0"] == want and t["live"]["qty0_source"] == src


def test_live_buy_blocked_by_sellability(tmp_path, monkeypatch):
    import asyncio, main
    main.db.init(str(tmp_path))
    monkeypatch.setattr(main, "live_active", lambda: True)
    monkeypatch.setattr(main, "OWNER_CHAT_ID", "1")
    monkeypatch.setattr(main, "TRADES", [])
    sent, calls = [], []

    async def bc(text, **k):
        sent.append(text)

    async def guard(m):
        return ""

    async def sell_bad(*a, **k):
        return {"ok": False, "status": "RISK", "notes": ["Нет маршрута ПРОДАЖИ"]}

    async def fake_buy(*a, **k):
        calls.append(1)
        return {}
    monkeypatch.setattr(main, "broadcast", bc)
    monkeypatch.setattr(main, "live_rug_guard", guard)
    monkeypatch.setattr(main.trader, "sellability", sell_bad)
    monkeypatch.setattr(main.trader, "buy", fake_buy)
    asyncio.run(main.live_buy({"symbol": "T", "mint": "MintX"}))
    assert not calls and any("Sellability RISK" in m for m in sent)
