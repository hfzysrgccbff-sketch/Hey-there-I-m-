"""Pure presentation helpers for the Elite dashboard."""


def security_summary(items: list[dict]) -> dict:
    """Summarize Anti-Rug statuses; absent/unrecognized statuses remain UNKNOWN."""
    out = {"risk": 0, "warn": 0, "clear": 0, "unknown": 0}
    for item in items:
        status = str(item.get("anti_rug_status") or "UNKNOWN").upper()
        out[status.lower() if status in {"RISK", "WARN", "CLEAR"} else "unknown"] += 1
    return out
