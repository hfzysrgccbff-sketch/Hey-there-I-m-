import pytest
import experiments as ex


def test_create_validates():
    s = {}
    ex.create(s, "wide-sl", {"sl_pct": 40.0}, 20)
    assert s["wide-sl"]["over"] == {"sl_pct": 40.0}
    for bad in ("", "a b", "x" * 30):
        with pytest.raises(ValueError):
            ex.create(s, bad, {"sl_pct": 1}, 5)
    with pytest.raises(ValueError):
        ex.create(s, "wide-sl", {"sl_pct": 1}, 5)
    with pytest.raises(ValueError):
        ex.create(s, "empty", {}, 5)


def test_quota():
    s = {}
    for i in range(ex.MAX_PER_USER):
        ex.create(s, f"e{i}", {"sl_pct": 10}, 5)
    with pytest.raises(ValueError):
        ex.create(s, "extra", {"sl_pct": 10}, 5)


def test_record_run_keeps_last_and_snapshot():
    s = {}
    ex.create(s, "e", {"sl_pct": 10}, 5)
    res = {"cmp": {"verdict": "INSUFFICIENT", "n": 4, "avg_a": 1.0, "avg_b": 2.0, "avg_diff": 1.0, "total_a": 1, "total_b": 2},
           "cfg_a": {}, "cfg_b": {}}
    for _ in range(8):
        ex.record_run(s, "e", res)
    assert len(s["e"]["runs"]) == 5 and s["e"]["runs"][-1]["verdict"] == "INSUFFICIENT"
    with pytest.raises(KeyError):
        ex.record_run(s, "nope", res)


def test_delete():
    s = {}
    ex.create(s, "e", {"sl_pct": 10}, 5)
    assert ex.delete(s, "e") and not ex.delete(s, "e")
