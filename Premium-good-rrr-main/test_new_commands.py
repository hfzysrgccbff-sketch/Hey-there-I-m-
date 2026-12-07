"""Static regression tests for discovery/risk command registration (no bot token required)."""
import ast
import re
from pathlib import Path

SOURCE = Path(__file__).with_name("main.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def test_new_commands_are_in_menu_help_and_have_handlers():
    expected = {"top", "new", "risk", "compare", "digest", "gem"}
    command_block = SOURCE.split("COMMANDS: list[tuple[str, str, str]] = [", 1)[1].split("\n]", 1)[0]
    menu_names = set(re.findall(r'^\s*\("([a-z_]+)"', command_block, re.M))
    assert expected <= menu_names
    handler_names = set()
    for node in ast.walk(TREE):
        if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr == "message":
                    if dec.args and isinstance(dec.args[0], ast.Call):
                        call = dec.args[0]
                        if isinstance(call.func, ast.Name) and call.func.id == "Command" and call.args and isinstance(call.args[0], ast.Constant):
                            handler_names.add(call.args[0].value)
    assert expected <= handler_names
    help_section = SOURCE.split("def help_text(", 1)[1].split("@dp.message", 1)[0]
    assert "COMMANDS" in help_section
    assert all(f'("{name}"' in command_block for name in expected)


def test_mint_validation_uses_solana_base58_and_expected_length():
    assert 'r"[1-9A-HJ-NP-Za-km-z]{32,44}"' in SOURCE
    assert "def _valid_mint" in SOURCE


def test_existing_command_handlers_remain_registered():
    for name in ("start", "help", "check", "pnl", "market", "paper", "live", "watch"):
        assert f'Command("{name}")' in SOURCE


def test_help_fits_telegram_limit_in_chunks():
    import main
    import i18n
    for lang in ("ru", "en"):
        i18n.LANG = lang
        try:
            text = i18n.tr(main.help_text())
        finally:
            i18n.LANG = "ru"
        chunks = main.split_message(text)
        assert all(0 < len(c) <= 4096 for c in chunks)
        assert "\n".join(chunks).replace("\n", "") == text.replace("\n", "")
