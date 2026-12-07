import strategy_lab as lab


def test_wallet_cohorts_require_repeated_shared_buys():
    events = [
        {"wallet": "A", "mint": "M1", "side": "buy"},
        {"wallet": "B", "mint": "M1", "side": "buy"},
        {"wallet": "A", "mint": "M2", "side": "buy"},
        {"wallet": "B", "mint": "M2", "side": "buy"},
        {"wallet": "C", "mint": "M2", "side": "sell"},
    ]
    result = lab.wallet_cohorts(events)
    assert result["status"] == "CLEAR"
    assert result["clusters"][0]["wallets"] == ["A", "B"]
    assert result["clusters"][0]["shared_mints"] == 2


def test_buyer_metrics_are_scoped_to_observed_wallets():
    events = [
        {"wallet": "A", "mint": "M", "side": "buy"},
        {"wallet": "A", "mint": "M", "side": "buy"},
        {"wallet": "B", "mint": "M", "side": "buy"},
        {"wallet": "C", "mint": "N", "side": "buy"},
    ]
    result = lab.buyer_metrics(events, "M")
    assert result["unique_observed_buyers"] == 2
    assert result["buy_events"] == 3
    assert result["top_wallet_event_share_pct"] == 66.7
    assert result["scope"] == "tracked_wallets_only"


def test_organic_activity_returns_unknown_without_observed_buys():
    assert lab.organic_activity([], "M")["status"] == "UNKNOWN"


def test_portfolio_risk_detects_exposure_and_concentration():
    positions = [
        {"status": "open", "mint": "M1", "size": 70},
        {"status": "open", "mint": "M1", "size": 20},
        {"status": "open", "mint": "M2", "size": 10},
    ]
    result = lab.portfolio_risk(positions, equity_usd=100, max_drawdown_pct=16)
    assert result["exposure_pct_of_equity"] == 100
    assert result["largest_token_share_pct"] == 90
    assert result["status"] == "WARN"
    assert len(result["warnings"]) == 3


def test_signal_replay_uses_only_recorded_closed_results():
    trades = [
        {"mint": "M1", "u": {"7": {"closed": "TP2", "exit_pct": 10, "hits": [50, 100]}}},
        {"mint": "M2", "u": {"7": {"closed": None, "exit_pct": 0, "hits": []}}},
    ]
    result = lab.signal_replay(trades, "7", tp1=50, tp2=100, tp3=200, sl=25,
                               tp1_share=50, tp2_share=25)
    assert result["sample_size"] == 1
    assert result["results"][0]["pnl_pct"] == 52.5
    assert result["status"] == "ESTIMATE"


def test_parameter_advisor_waits_for_sufficient_sample():
    result = lab.parameter_advice({"status": "ESTIMATE", "sample_size": 4})
    assert result["status"] == "UNKNOWN"
    assert result["suggestions"] == []


def test_missed_runners_only_use_supplied_user_calls():
    result = lab.missed_runners([{"mint": "M", "peak_pct": 250, "pct": 40}], 100)
    assert result["runners_over_threshold"] == 1
    assert result["top"][0]["peak_pct"] == 250


def test_execution_quality_counts_pending_confirmations():
    result = lab.execution_quality([{"status": "pending_confirmation"}])
    assert result["status"] == "WARN"
    assert result["pending_confirmation"] == 1


def test_signal_replay_prefers_saved_historical_settings():
    trades = [{"mint": "OLD", "u": {"7": {
        "closed": "TP1", "exit_pct": -5, "hits": [30], "tp_pct": [30, 80, 150],
        "tp1_sell_pct": 40, "tp2_sell_pct": 30,
    }}}]
    result = lab.signal_replay(trades, "7", tp1=50, tp2=100, tp3=200, sl=25)
    assert result["results"][0]["pnl_pct"] == 9.0
    assert result["legacy_settings_count"] == 0
    assert result["results"][0]["settings_source"] == "signal_snapshot"


def test_rejected_summary_counts_reason_and_later_runner():
    result = lab.rejected_summary([{
        "mint": "M", "reason": "EARLY_SCORE", "reject_price": 0.01,
        "current_price": 0.015, "peak_price": 0.03,
    }])
    assert result["tracked_rejections"] == 1
    assert result["reason_counts"] == {"EARLY_SCORE": 1}
    assert result["rejected_runners"] == 1
    assert result["top_runners"][0]["peak_pct"] == 200.0


def _rej(reason, n, peak_x, cur_x):
    return [{"reason": reason, "reject_price": 1.0, "peak_price": peak_x, "current_price": cur_x} for _ in range(n)]


def test_reason_stats_verdicts():
    rows = _rej("A", 10, 3.0, 2.0) + _rej("B", 10, 1.0, 0.2) + _rej("C", 3, 5.0, 5.0) + _rej("D", 10, 1.2, 0.9)
    rows += [{"reason": "A", "reject_price": None}]
    st = {x["reason"]: x for x in lab.reason_stats(rows)}
    assert st["A"]["verdict"] == "COSTLY" and st["A"]["unknown_price"] == 1 and st["A"]["runner_rate"] == 100.0
    assert st["B"]["verdict"] == "PROTECTIVE" and st["B"]["dump_rate"] == 100.0
    assert st["C"]["verdict"] == "INSUFFICIENT"
    assert st["D"]["verdict"] == "MIXED"


def test_rejected_summary_includes_by_reason_and_empty_safe():
    assert lab.rejected_summary([])["by_reason"] == []
    assert lab.rejected_summary(_rej("A", 2, 2.0, 1.0))["by_reason"][0]["priced"] == 2
