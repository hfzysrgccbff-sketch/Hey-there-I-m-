from pathlib import Path

BASE = Path(__file__).parent

def test_phase9_tabs_and_detail_modal_exist():
    html = (BASE / "webapp" / "index.html").read_text()
    for marker in ('id="t_scanner"', 'id="t_smart"', "function scanner(s)", "function smartMoney(s)", "function tokenDetail(t)", "id=\"token_detail\""):
        assert marker in html

def test_scanner_has_risk_and_score_filters():
    html = (BASE / "webapp" / "index.html").read_text()
    assert 'id="scan_risk"' in html
    assert 'id="scan_score"' in html
    assert 'id="scan_q"' in html

def test_state_payload_exposes_explanations():
    main = (BASE / "main.py").read_text()
    assert '"anti_rug_checks"' in main
    assert '"anti_rug_coverage"' in main
    assert '"gem_components"' in main
    assert '"gem_notes"' in main
