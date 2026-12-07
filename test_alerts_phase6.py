import db


def test_alert_dedupe_persists_and_respects_cooldown(tmp_path):
    db.init(str(tmp_path))
    assert db.claim_alert("ANTI_RUG:mint-1", 1000.0, 3600)
    assert not db.claim_alert("ANTI_RUG:mint-1", 1200.0, 3600)
    assert db.claim_alert("ANTI_RUG:mint-1", 5000.0, 3600)


def test_alert_dedupe_is_per_kind_and_mint(tmp_path):
    db.init(str(tmp_path))
    assert db.claim_alert("ANTI_RUG:mint-1", 1000.0, 3600)
    assert db.claim_alert("LIQ_REMOVAL:mint-1", 1000.0, 3600)
    assert db.claim_alert("ANTI_RUG:mint-2", 1000.0, 3600)
