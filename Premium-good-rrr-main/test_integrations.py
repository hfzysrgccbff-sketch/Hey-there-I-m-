import asyncio, json, re, pathlib


def _main(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "1:AAFakeTokenFakeTokenFakeTokenFakeTok")
    monkeypatch.setenv("OWNER_CHAT_ID", "42")
    import main
    return main


class Req(dict):
    def __init__(self, uid):
        super().__init__(uid=uid)


def test_integrations_never_return_values(monkeypatch):
    main = _main(monkeypatch)
    monkeypatch.setattr(main, "is_owner", lambda u: u == 42)
    monkeypatch.setenv("CHEAPDEV_API_KEY", "super-secret-value-123")
    monkeypatch.setenv("X_BEARER_TOKEN", "")
    r = asyncio.run(main.api_integrations(Req(42)))
    text = r.body.decode()
    assert "super-secret-value-123" not in text
    by = {i["name"]: i for i in json.loads(text)["items"]}
    assert by["CHEAPDEV_API_KEY"]["set"] is True and by["X_BEARER_TOKEN"]["set"] is False
    assert asyncio.run(main.api_integrations(Req(7))).status == 403


def test_every_setting_lands_in_a_group(monkeypatch):
    main = _main(monkeypatch)
    html = pathlib.Path("webapp/index.html").read_text(encoding="utf-8")
    fn = re.search(r"function setGroupOf\(k\)\{(.*?)\n\}", html, re.S).group(1)
    pats = re.findall(r"if\(/(.*?)/\.test\(k\)\)return '(\w+)'", fn)
    groups = {g for g in re.findall(r"\['(\w+)','", html.split("const SET_GROUPS=")[1].split("];")[0])}
    for k in main.SETTING_SPECS:
        if k.startswith("PROTO_"):
            continue
        g = next((g for p, g in pats if re.search(p.replace("\\\\", "\\"), k)), "other")
        assert g in groups, k
