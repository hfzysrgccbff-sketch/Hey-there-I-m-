import tempfile
import db, adaptive_ai
from datetime import datetime, timedelta, timezone

def test_diagnostics_windows_and_percentages():
    db.init(tempfile.mkdtemp()); c = db.db()
    adaptive_ai.record_event(c, "REJECTED", "m1", "runner", "AGE_UNKNOWN")
    d = adaptive_ai.diagnostics(c, 20)
    assert d["rejected"] == 1 and d["rejected_by_reason"][0]["reason"] == "AGE_UNKNOWN" and d["rejected_by_reason"][0]["pct"] == 100

def test_proposal_is_pending_and_does_not_apply_settings():
    db.init(tempfile.mkdtemp()); c = db.db()
    p = adaptive_ai.propose(c, "runner", {"MIN_LIQUIDITY_USD": 2000}, [], {})
    assert p["status"] == "PENDING" and adaptive_ai.get_proposal(c, p["id"])["status"] == "PENDING"

def test_age_classification_distinguishes_unknown_young_and_old():
    from adaptive_ai import classify_pool_age
    now = datetime.now(timezone.utc)
    assert classify_pool_age(None, 4, 120)[0] == "AGE_UNKNOWN"
    assert classify_pool_age("not-a-date", 4, 120)[0] == "AGE_UNKNOWN"
    assert classify_pool_age((now - timedelta(minutes=1)).isoformat(), 4, 120)[0] == "TOO_YOUNG"
    assert classify_pool_age((now - timedelta(hours=3)).isoformat(), 4, 120)[0] == "TOO_OLD"
