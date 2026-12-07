import dashboard


def test_security_summary_counts_unknown_and_unexpected_as_unknown():
    assert dashboard.security_summary([
        {"anti_rug_status": "RISK"},
        {"anti_rug_status": "WARN"},
        {"anti_rug_status": "CLEAR"},
        {"anti_rug_status": "UNKNOWN"},
        {},
        {"anti_rug_status": "NOT_A_STATUS"},
    ]) == {"risk": 1, "warn": 1, "clear": 1, "unknown": 3}


def test_security_summary_empty():
    assert dashboard.security_summary([]) == {"risk": 0, "warn": 0, "clear": 0, "unknown": 0}
