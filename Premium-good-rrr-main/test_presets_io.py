import main


def test_export_import_roundtrip():
    txt = main.export_settings("owner")
    assert "Мин. ликвидность" in txt or ":" in txt
    applied, problems = main.import_settings(main.OWNER_CHAT_ID if hasattr(main, "OWNER_CHAT_ID") else 1, "неизвестная строка: 5")
    assert applied == [] and problems


def test_user_presets_empty_default():
    assert main._user_presets("nobody-xyz") == {}
