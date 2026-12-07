import main


def test_verdict_unknown_without_report():
    v = main.token_verdict({}, {}, {}, 30, 50, 10, False)
    assert v["label"] == "UNKNOWN"


def test_verdict_rugged_is_avoid():
    assert main.token_verdict({}, {}, {"rugged": True}, 30, 50, 10, True)["label"] == "AVOID"


def test_verdict_gem_and_authority_downgrade():
    a = {"gem_score": {"score": 80, "confidence": 80}, "anti_rug2": {"status": "CLEAR"}}
    assert main.token_verdict(a, {}, {"x": 1}, 600, 30, 20, True)["label"] == "GEM"
    assert main.token_verdict(a, {"mint_auth": True}, {"x": 1}, 600, 30, 20, True)["label"] == "HIGH RISK"
    assert main.token_verdict(a, {}, {"x": 1}, 30, 60, 10, True)["label"] == "POTENTIAL RUNNER"
