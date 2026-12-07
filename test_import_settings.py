import os
os.environ.setdefault("BOT_TOKEN", "x")
os.environ.setdefault("OWNER_CHAT_ID", "1")
import main as m


def test_import_roundtrip_and_validation(monkeypatch):
    monkeypatch.setattr(m, "save_settings", lambda: None)
    monkeypatch.setattr(m.db, "audit", lambda *a, **k: None)
    m.USERS["2"] = "u"
    applied, problems = m.import_settings(2, "Мин. ликвидность, $: 4000\nPaper: комиссия за сторону, %: 0,5\nRugCheck обязателен: выкл\nВсе Advanced Alerts: выкл")
    assert not problems and m.uset(2, "MIN_LIQUIDITY_USD") == 4000 and m.uset(2, "PAPER_FEE_PCT") == 0.5
    assert m.uset(2, "ALERT_SNIPERS") is False and m.uset(2, "RUGCHECK_REQUIRED") is False
    applied, problems = m.import_settings(2, "Stop Loss, %: 500\nСканирование включено: выкл\nЧто-то: 1")
    assert applied == [] and len(problems) == 3
    applied, problems = m.import_settings(2, m.export_settings(2))
    assert not problems


def test_closed_trade_result_includes_tp_partials(monkeypatch):
    monkeypatch.setattr(m, "save_settings", lambda: None)
    uid = m.OWNER_CHAT_ID
    pos = {"status": "closed", "reason": "LIQ_REMOVAL", "size": 50.0, "pnl_pct": 102.6}
    t = {"status": "closed", "exit_pct": -11.9, "hits": [40.0, 150.0], "paper": pos,
         "u": {str(uid): {"closed": "LIQ_REMOVAL", "exit_pct": -11.9, "hits": [40.0, 150.0]}}}
    assert m.user_view(t, uid) == ("closed", 102.6)
    del t["paper"]  # без paper-позиции: 60% на +40, 25% на +150, 15% по -11.9
    tp1, tp2 = m.uset(uid, "TP1_PCT"), m.uset(uid, "TP2_PCT")
    f1, f2 = m.uset(uid, "PAPER_TP1_SELL_PCT") / 100, m.uset(uid, "PAPER_TP2_SELL_PCT") / 100
    for u in (t, t["u"][str(uid)]):
        u["hits"] = [tp1, tp2]
    expected = round(f1 * tp1 + f2 * tp2 + (1 - f1 - f2) * -11.9, 1)
    assert m.user_view(t, uid) == ("closed", expected)
    t["u"][str(uid)]["hits"] = []  # тейков не было: результат = цена выхода
    assert m.user_view(t, uid) == ("closed", -11.9)


def test_wallet_report_exists():
    import intel
    assert callable(intel.wallet_report)
