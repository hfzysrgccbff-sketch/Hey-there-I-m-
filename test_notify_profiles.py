import asyncio, json
import main


class R(dict):
    def __init__(self, uid, method, body=None):
        super().__init__(uid=uid)
        self.method, self._b, self.query = method, body, {}

    async def json(self):
        return self._b


def call(uid, method, body=None):
    r = asyncio.run(main.api_notify_profiles(R(uid, method, body)))
    return r.status, json.loads(r.text)


def test_save_and_apply_on_mode_switch(tmp_path):
    import db
    db.init(str(tmp_path))
    uid = "99001"
    st, d = call(uid, "POST", {"mode": "aggro", "settings": {"ALERT_SNIPERS": False, "WATCH_ALERT_PCT": 25}})
    assert st == 200 and d["profiles"]["aggro"]["ALERT_SNIPERS"] is False
    main.apply_preset(uid, "aggro")
    assert main.uset(uid, "ALERT_SNIPERS") is False and main.uset(uid, "WATCH_ALERT_PCT") == 25
    main.apply_preset(uid, "classic")          # у classic профиля нет: настройки не трогаются
    assert main.uset(uid, "ALERT_SNIPERS") is False


def test_validation(tmp_path):
    import db
    db.init(str(tmp_path))
    assert call("99002", "POST", {"mode": "x", "settings": {"ALERT_SNIPERS": True}})[0] == 400
    assert call("99002", "POST", {"mode": "aggro", "settings": {"MIN_LIQUIDITY_USD": 1}})[0] == 400
    assert call("99002", "POST", {"mode": "aggro", "settings": {}})[0] == 400
