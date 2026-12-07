import json, sqlite3, tempfile
from datetime import datetime, timedelta, timezone
import pytest
import db, adaptive_ai as a

SPECS = {"MIN_LIQUIDITY_USD": ("float", 0, 1e9, ""), "MIN_VOLUME_5M_USD": ("float", 0, 1e9, ""),
         "MIN_AGE_MINUTES": ("int", 0, 100000, ""), "MAX_AGE_HOURS": ("int", 1, 10000, ""),
         "MAX_RISK_SCORE": ("int", 0, 100, ""), "MIN_TXNS_5M": ("int", 0, 1000, ""), "SL_PCT": ("float", 1, 90, "")}
NOW = datetime.now(timezone.utc)

@pytest.fixture()
def conn():
    db.init(tempfile.mkdtemp())
    return db.db()

def ev(conn, kind, mint, mode, reason="", ago_min=1):
    ts = (NOW - timedelta(minutes=ago_min)).isoformat()
    conn.execute("INSERT INTO scan_diagnostics(ts,mint,reason,mode,kind) VALUES(?,?,?,?,?)", (ts, mint, reason or kind, mode, kind))

def rej(conn, mint, mode, reason, reject, peak, cur):
    ev(conn, "REJECTED", mint, mode, reason, 5)
    conn.execute("INSERT INTO scan_rejections(mint,name,symbol,reason,first_seen,last_seen,reject_price,current_price,peak_price,liquidity,age_minutes,fdv_usd,rejection_count) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1)",
                 (mint, "n", "s", reason, NOW.isoformat(), NOW.isoformat(), reject, cur, peak, 1, 1, 1))

# ---- age
def test_age_formats_and_boundaries():
    n = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    ms = int((n - timedelta(minutes=30)).timestamp() * 1000)
    for v in (ms, ms // 1000, str(ms), (n - timedelta(minutes=30)).isoformat(), "2026-01-01T11:30:00Z", "2026-01-01T11:30:00"):
        r, age = a.classify_pool_age(v, 10, 60 * 24, now=n)
        assert r == "OK" and abs(age - 30) < 0.1, v
    f = lambda m: (n - timedelta(minutes=m)).isoformat()
    assert a.classify_pool_age(f(10), 10, 60, now=n)[0] == "OK"          # age == min
    assert a.classify_pool_age(f(9.9), 10, 60, now=n)[0] == "TOO_YOUNG"
    assert a.classify_pool_age(f(60), 10, 60, now=n)[0] == "OK"          # age == max
    assert a.classify_pool_age(f(60.1), 10, 60, now=n)[0] == "TOO_OLD"
    for bad in (None, "", "x", 0, "0", True, f(-30)):
        assert a.classify_pool_age(bad, 10, 60, now=n) == ("AGE_UNKNOWN", None), bad
    assert a.classify_pool_age(f(-2), 0, 60, now=n)[0] == "OK"          # small clock skew is not unknown

# ---- stats
def test_windows_are_time_based_and_modes_separate(conn):
    for i in range(600):  # far more than 500 rows, mostly old
        ev(conn, "REJECTED", f"old{i}", "runner", "ACTIVITY", ago_min=600)
    ev(conn, "FOUND", "m1", "all"); ev(conn, "CHECKED", "m1", "runner"); ev(conn, "PASSED", "m1", "runner"); ev(conn, "SIGNAL", "m1", "runner")
    ev(conn, "CHECKED", "m2", "classic"); ev(conn, "REJECTED", "m2", "classic", "AGE_UNKNOWN")
    ev(conn, "PENDING", "p1", "all"); ev(conn, "CHECKED", "m3", "runner", ago_min=40); ev(conn, "REJECTED", "m3", "runner", "TOO_OLD", ago_min=40)
    r20, r60, r24 = (a.diagnostics(conn, p, "runner") for p in (20, 60, 1440))
    assert (r20["checked"], r20["passed"], r20["signals"], r20["rejected"], r20["found"], r20["pending"]) == (1, 1, 1, 0, 1, 1)
    assert r20["pass_pct"] == 100.0
    assert r60["checked"] == 2 and r60["rejected"] == 1 and r60["rejected_by_reason"][0]["reason"] == "TOO_OLD"
    assert r24["rejected"] == 601
    c20 = a.diagnostics(conn, 20, "classic")
    assert c20["checked"] == 1 and c20["missing_data"] == 1 and c20["signals"] == 0

def test_api_errors_by_source(conn):
    conn.execute("INSERT INTO api_errors(ts,source,status,message) VALUES(?,?,?,?)", (NOW.isoformat(), "gecko", 429, "x"))
    conn.execute("INSERT INTO api_errors(ts,source,status,message) VALUES(?,?,?,?)", ((NOW - timedelta(hours=2)).isoformat(), "jup", 500, "x"))
    assert a.diagnostics(conn, 20)["api_errors_by_source"] == {"gecko": 1}
    assert a.diagnostics(conn, 1440)["api_errors"] == 2

# ---- proposals
def seed_liq(conn, mode, n=12, good=4):
    for i in range(n):
        rej(conn, f"{mode}{i}", mode, "LIQUIDITY_OR_VOLUME", 1.0, 2.5 if i < good else 1.1, 1.8 if i < good else 0.9)
    for i in range(12):
        rej(conn, f"{mode}rug{i}", mode, "RUGCHECK", 1.0, 5.0, 4.0)

def test_proposal_modes_independent_and_protection_untouched(conn):
    seed_liq(conn, "runner")
    cur = {"MIN_LIQUIDITY_USD": 2000, "MIN_VOLUME_5M_USD": 500, "MAX_RISK_SCORE": 85}
    p = a.propose(conn, "runner", cur, [], SPECS)
    assert set(p["changes"]) == {"MIN_LIQUIDITY_USD", "MIN_VOLUME_5M_USD"}
    assert p["changes"]["MIN_LIQUIDITY_USD"]["suggested"] == 1600 and p["status"] == "PENDING"
    assert "potential" in json.dumps(p["evidence"]) and p["evidence"]["protected"][0]["reason"] == "RUGCHECK"
    assert a.propose(conn, "classic", {"MIN_LIQUIDITY_USD": 10000}, [], SPECS)["changes"] == {}
    assert a.get_proposal(conn, p["id"])["status"] == "PENDING"          # classic proposal must not expire the runner one
    assert cur["MIN_LIQUIDITY_USD"] == 2000                               # nothing applied

def test_floor_and_negative_real_results_block(conn):
    seed_liq(conn, "runner")
    p = a.propose(conn, "runner", {"MIN_LIQUIDITY_USD": 1000, "MIN_VOLUME_5M_USD": 200}, [], SPECS)
    assert p["changes"] == {}                                             # already at hard floor
    bad = [{"mode": "runner", "pnl_pct": -20} for _ in range(12)]
    p = a.propose(conn, "runner", {"MIN_LIQUIDITY_USD": 2000, "MIN_VOLUME_5M_USD": 500}, bad, SPECS)
    assert p["changes"] == {} and any("в минусе" in n for n in p["evidence"]["notes"])

def test_potential_is_not_profit_and_small_sample_ignored(conn):
    for i in range(5): rej(conn, f"s{i}", "runner", "LIQUIDITY_OR_VOLUME", 1, 10, 9)
    p = a.propose(conn, "runner", {"MIN_LIQUIDITY_USD": 2000, "MIN_VOLUME_5M_USD": 500}, [], SPECS)
    assert p["changes"] == {} and p["evidence"]["realized"]["closed"] == 0
    assert a.rejection_outcomes(conn, "runner")["LIQUIDITY_OR_VOLUME"]["x10"] == 5

# ---- apply / journal / rollback
class Store:
    def __init__(self, **v): self.v = dict(v); self.fail_after = None; self.calls = 0
    def get(self, k): return self.v[k]
    def set(self, vals):
        for i, (k, x) in enumerate(vals.items()):
            if self.fail_after is not None and i >= self.fail_after: raise RuntimeError("disk full")
            self.v[k] = x

def mk(conn):
    seed_liq(conn, "runner")
    s = Store(MIN_LIQUIDITY_USD=2000, MIN_VOLUME_5M_USD=500, MAX_RISK_SCORE=85)
    p = a.propose(conn, "runner", dict(s.v), [], SPECS)
    return s, p

def test_no_change_without_confirmation_and_partial_apply_with_override(conn):
    s, p = mk(conn)
    assert s.v["MIN_LIQUIDITY_USD"] == 2000
    a.edit_value(conn, p["id"], "MIN_LIQUIDITY_USD", 1700, "owner", SPECS)
    r = a.apply_proposal(conn, p["id"], "owner", s.get, s.set, SPECS, keys=["MIN_LIQUIDITY_USD"])
    assert r["ok"] and s.v == {"MIN_LIQUIDITY_USD": 1700, "MIN_VOLUME_5M_USD": 500, "MAX_RISK_SCORE": 85}
    acts = [h["action"] for h in a.history(conn, "runner")]
    assert {"PROPOSED", "EDITED", "ACCEPTED", "APPLIED"} <= set(acts)
    ap = [h for h in a.history(conn) if h["action"] == "APPLIED"][0]
    assert ap["before"] == {"MIN_LIQUIDITY_USD": 2000} and ap["after"] == {"MIN_LIQUIDITY_USD": 1700} and ap["ts"] and ap["detail"]
    with pytest.raises(ValueError): a.apply_proposal(conn, p["id"], "owner", s.get, s.set, SPECS)  # already processed

def test_validation_blocks_before_any_write(conn):
    s, p = mk(conn)
    for k, v in (("MIN_LIQUIDITY_USD", 10), ("MIN_LIQUIDITY_USD", "abc"), ("MIN_LIQUIDITY_USD", -5)):
        with pytest.raises(ValueError): a.apply_proposal(conn, p["id"], "o", s.get, s.set, SPECS, overrides={k: v})
    with pytest.raises(ValueError): a.edit_value(conn, p["id"], "MAX_RISK_SCORE", 99, "o", SPECS)   # protection key
    with pytest.raises(ValueError): a.clean_value("MAX_RISK_SCORE", 99, SPECS, "runner")
    assert s.v["MIN_LIQUIDITY_USD"] == 2000 and a.get_proposal(conn, p["id"])["status"] == "PENDING"

def test_failed_apply_restores_previous_values(conn):
    s, p = mk(conn)
    class Flaky(Store):
        def set(self, vals):
            self.calls += 1
            if self.calls == 1:                     # first write fails midway; restore call succeeds
                self.v[next(iter(vals))] = 1
                raise RuntimeError("boom")
            super().set(vals)
    f = Flaky(**s.v)
    r = a.apply_proposal(conn, p["id"], "o", f.get, f.set, SPECS)
    assert not r["ok"] and r["rolled_back"] and f.v == s.v
    assert a.get_proposal(conn, p["id"])["status"] == "FAILED"
    assert "APPLY_FAILED_ROLLED_BACK" in [h["action"] for h in a.history(conn)]

def test_reject_and_rollback_only_touch_changed_keys(conn):
    s, p = mk(conn)
    a.reject_proposal(conn, p["id"], "o")
    assert a.get_proposal(conn, p["id"])["status"] == "REJECTED" and s.v["MIN_LIQUIDITY_USD"] == 2000
    p2 = a.propose(conn, "runner", dict(s.v), [], SPECS)
    a.apply_proposal(conn, p2["id"], "o", s.get, s.set, SPECS, keys=["MIN_LIQUIDITY_USD"])
    s.v["MAX_RISK_SCORE"] = 70                                          # unrelated change made later
    s.v["MIN_VOLUME_5M_USD"] = 777
    r = a.rollback(conn, p2["id"], "o", s.get, s.set)
    assert s.v == {"MIN_LIQUIDITY_USD": 2000, "MIN_VOLUME_5M_USD": 777, "MAX_RISK_SCORE": 70}
    assert a.get_proposal(conn, p2["id"])["status"] == "ROLLED_BACK"
    with pytest.raises(ValueError): a.rollback(conn, p2["id"], "o", s.get, s.set)

def test_problem_tokens(conn):
    ev(conn, "REJECTED", "unk", "runner", "AGE_UNKNOWN"); rej(conn, "missed", "runner", "ACTIVITY", 1, 3, 2)
    kinds = {x["kind"] for x in a.problem_tokens(conn, "runner")}
    assert kinds == {"MISSING_DATA", "MISSED_POTENTIAL"}
