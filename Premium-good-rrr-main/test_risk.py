import risk

OPEN = lambda m, s=50: {"status": "open", "mint": m, "size": s}
CLOSED = lambda pnl, d: {"status": "closed", "mint": "x", "size": 50, "pnl_usd": pnl, "closed": d + "T10:00:00+00:00"}
G = lambda **k: risk.entry_gate(**{**dict(positions=[], equity=1000, start_equity=1000, mint="m", size_usd=50, today="2026-12-05"), **k})


def test_defaults_allow():
    assert G() == (True, "")
    assert G(positions=[OPEN(str(i)) for i in range(30)])[0]


def test_kill_switch_priority():
    assert G(kill_switch=True)[0] is False


def test_max_positions():
    assert G(positions=[OPEN("a"), OPEN("b")], max_positions=2)[0] is False
    assert G(positions=[OPEN("a")], max_positions=2)[0] is True


def test_duplicate_mint_blocked():
    assert G(positions=[OPEN("m")])[0] is False


def test_exposure_cap_and_unknown_equity_fail_closed():
    assert G(positions=[OPEN("a", 400)], max_exposure_pct=40, size_usd=50)[0] is False
    assert G(positions=[OPEN("a", 100)], max_exposure_pct=40)[0] is True
    assert G(equity=0, max_exposure_pct=40)[0] is False


def test_daily_loss_only_counts_today():
    ps = [CLOSED(-60, "2026-12-05"), CLOSED(-500, "2026-12-04")]
    assert G(positions=ps, daily_loss_pct=5)[0] is False
    assert G(positions=ps, daily_loss_pct=7)[0] is True
    assert risk.realized_today(ps, "2026-12-05") == -60


def test_per_token_cap():
    assert G(max_per_token_usd=40)[0] is False


def test_integration_blocks_and_default_off(tmp_path, monkeypatch):
    import main
    main.db.init(str(tmp_path))
    main.PAPER_ACCT.clear(); main.PAPER_ACCT.update(main.paper.new_account(1000.0))
    monkeypatch.setattr(main, "TRADES", [])
    monkeypatch.setattr(main, "OWNER_CHAT_ID", "1")
    t = lambda m: {"mint": m, "symbol": m, "found_at": "x"}
    a = t("A"); main.TRADES.append(a)
    main.paper_open(a, 1.0, 100000.0, "1")
    assert a.get("paper")                      # defaults off: opens
    monkeypatch.setattr(main, "RISK_KILL_SWITCH", True)
    b = t("B"); main.TRADES.append(b)
    main.paper_open(b, 1.0, 100000.0, "1")
    assert not b.get("paper")                  # kill switch blocks
    monkeypatch.setattr(main, "RISK_KILL_SWITCH", False)
    monkeypatch.setattr(main, "RISK_MAX_POSITIONS", 1.0)
    c = t("C"); main.TRADES.append(c)
    main.paper_open(c, 1.0, 100000.0, "1")
    assert not c.get("paper")                  # position cap blocks


def _rows(spec):
    return [{"mint": m, "wallet": w, "buys": 1} for m, ws in spec.items() for w in ws]


def test_correlated_open_counts_shared_buyers():
    rows = _rows({"NEW": ["a", "b", "c", "d"], "A": ["a", "b", "c"], "B": ["a", "x"]})
    assert risk.correlated_open("NEW", ["A", "B"], rows) == {"A": 3}


def test_correlated_ignores_router_wallets_and_unknown():
    many = {f"M{i}": ["bot"] for i in range(50)}
    rows = _rows({"NEW": ["bot"], "A": ["bot"], **many})
    assert risk.correlated_open("NEW", ["A"], rows, min_shared=1) == {}
    assert risk.correlated_open("NEW", ["A"], []) == {}


def test_correlation_gate():
    rows = _rows({"NEW": ["a", "b", "c"], "A": ["a", "b", "c"]})
    assert risk.correlation_gate(0, "NEW", ["A"], rows) == (True, "")
    ok, why = risk.correlation_gate(1, "NEW", ["A"], rows)
    assert not ok and "корреляция" in why
    assert risk.correlation_gate(2, "NEW", ["A"], rows)[0]


def test_integration_correlation_block(tmp_path, monkeypatch):
    import main
    main.db.init(str(tmp_path))
    main.PAPER_ACCT.clear(); main.PAPER_ACCT.update(main.paper.new_account(1000.0))
    monkeypatch.setattr(main, "TRADES", [])
    monkeypatch.setattr(main, "OWNER_CHAT_ID", "1")
    with main.db._lock:
        main.db.db().executemany(
            "INSERT INTO pool_flow_wallets(mint,wallet,buys,sells,first_slot,last_slot,updated_at) VALUES (?,?,?,?,?,?,?)",
            [(m, w, 1, 0, 1, 1, "x") for m in ("A", "B") for w in ("w1", "w2", "w3")])
    a = {"mint": "A", "symbol": "A", "found_at": "x"}; main.TRADES.append(a)
    main.paper_open(a, 1.0, 100000.0, "1")
    assert a.get("paper")
    monkeypatch.setattr(main, "RISK_MAX_CORRELATED", 1.0)
    b = {"mint": "B", "symbol": "B", "found_at": "x"}; main.TRADES.append(b)
    main.paper_open(b, 1.0, 100000.0, "1")
    assert not b.get("paper")


def test_concentration_limit():
    kw = dict(positions=[], equity=1000, start_equity=1000, mint="M")
    assert risk.entry_gate(size_usd=200, max_position_pct=10, **kw)[0] is False
    assert risk.entry_gate(size_usd=100, max_position_pct=10, **kw)[0] is True
    assert risk.entry_gate(size_usd=100, max_position_pct=0, **{**kw, "equity": 0})[0] is True
    assert risk.entry_gate(size_usd=100, max_position_pct=10, **{**kw, "equity": 0})[0] is False


def test_trade_risk_limit_fails_closed():
    kw = dict(positions=[], equity=1000, start_equity=1000, mint="M", size_usd=100)
    assert risk.entry_gate(max_trade_risk_pct=2, stop_loss_pct=30, **kw)[0] is False  # 3% > 2%
    assert risk.entry_gate(max_trade_risk_pct=3, stop_loss_pct=30, **kw)[0] is True
    assert risk.entry_gate(max_trade_risk_pct=2, stop_loss_pct=0, **kw)[0] is False
