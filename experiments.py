"""Saved A/B experiments: named variants of TP/SL settings, per user, with stored result snapshots.

Pure helpers over a plain dict (persisted by the caller). An experiment never changes the user's
settings: it only describes variant B; running it replays the same signals and candles for both.
"""
from __future__ import annotations
import re
import time

MAX_PER_USER = 10
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,24}$")


def create(store: dict, name: str, over: dict, n: int, now: float | None = None) -> None:
    """Add experiment `name`. ValueError on bad name, duplicate, empty variant or quota."""
    if not NAME_RE.match(name or ""):
        raise ValueError("имя: 1-24 символа, буквы, цифры, _ и -")
    if name in store:
        raise ValueError(f"эксперимент {name} уже есть")
    if not over:
        raise ValueError("у варианта B нет параметров")
    if len(store) >= MAX_PER_USER:
        raise ValueError(f"не больше {MAX_PER_USER} экспериментов, удалите ненужные")
    store[name] = {"over": dict(over), "n": int(n), "created": now or time.time(), "runs": []}


def record_run(store: dict, name: str, res: dict, keep: int = 5, now: float | None = None) -> dict:
    """Store a compact snapshot of run_ab() output. Raises KeyError if the experiment is missing."""
    c = res["cmp"]
    snap = {"ts": now or time.time(), "verdict": c.get("verdict", "UNKNOWN"), "n": c.get("n", 0),
            "avg_a": c.get("avg_a"), "avg_b": c.get("avg_b"), "avg_diff": c.get("avg_diff"),
            "total_a": c.get("total_a"), "total_b": c.get("total_b"), "cfg_a": res.get("cfg_a"), "cfg_b": res.get("cfg_b")}
    runs = store[name]["runs"]
    runs.append(snap)
    del runs[:-keep]
    return snap


def delete(store: dict, name: str) -> bool:
    return store.pop(name, None) is not None
