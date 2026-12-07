import re, shutil, subprocess, pathlib, pytest

HTML = pathlib.Path(__file__).with_name("webapp").joinpath("index.html").read_text(encoding="utf-8")


def test_three_separate_pnl_cards():
    for key in ("real", "paper", "hypo"):
        assert f'data-pnl="{key}"' in HTML
    assert "не складывать" in HTML and "не прибыль" in HTML


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_inline_js_parses(tmp_path):
    js = "\n".join(re.findall(r"<script>(.*?)</script>", HTML, re.S))
    f = tmp_path / "a.js"
    f.write_text(js, encoding="utf-8")
    assert subprocess.run(["node", "--check", str(f)], capture_output=True).returncode == 0
