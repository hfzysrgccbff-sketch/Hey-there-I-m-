import os
os.environ.setdefault("BOT_TOKEN", "x")
os.environ.setdefault("OWNER_CHAT_ID", "1")
import asyncio, json, re
import filter_groups as fg
import db, main


class Req(dict):
    def __init__(self, uid="1"):
        super().__init__(uid=uid)
        self.query = {}


def test_groups_cover_ten_and_known_keys():
    assert len(fg.GROUPS) == 10
    for _, _, keys in fg.GROUPS:
        for k in keys:
            assert k in main.SETTING_SPECS and k in main.PER_USER_KEYS and k in fg.HELP


def test_presets_use_valid_values():
    for p in fg.PRESETS.values():
        for k, v in p["values"].items():
            t, lo, hi, _ = main.SETTING_SPECS[k]
            if t == "bool":
                assert isinstance(v, bool)
            else:
                assert lo <= v <= hi, k


def test_diff_only_changes():
    assert fg.diff({"a": 1, "b": 2}, {"a": 1, "b": 3}) == [{"key": "b", "old": 3, "new": 2}]


def test_api_filters_payload(tmp_path):
    old = (db._conn, db._path)
    db.init(str(tmp_path))
    try:
        d = json.loads(asyncio.run(main.api_filters(Req())).body)
    finally:
        db._conn, db._path = old
    assert len(d["groups"]) == 10 and len(d["presets"]) == 5
    assert [m["label"] for m in d["modes"]] == ["Runners", "Gems"]
    item = d["groups"][0]["items"][0]
    assert {"key", "value", "default", "help", "min", "max"} <= set(item)


def test_neutral_values_are_valid_and_permissive():
    for _, _, keys in fg.GROUPS:
        for k, v in fg.neutral_values(keys, main.SETTING_SPECS).items():
            t, lo, hi, _ = main.SETTING_SPECS[k]
            if t == "bool":
                assert v is False
            else:
                assert lo <= v <= hi
    n = fg.neutral_values(["MAX_MCAP_USD", "MIN_LIQUIDITY_USD", "MAX_RISK_SCORE", "MAX_AGE_HOURS"], main.SETTING_SPECS)
    assert n == {"MAX_MCAP_USD": 1e12, "MIN_LIQUIDITY_USD": 0, "MAX_RISK_SCORE": 100, "MAX_AGE_HOURS": 10000}


class JReq(Req):
    def __init__(self, body, uid="1"):
        super().__init__(uid)
        self._b = body

    async def json(self):
        return self._b


def test_group_toggle_off_on_restores(tmp_path):
    old = (db._conn, db._path)
    db.init(str(tmp_path))
    saved = {k: getattr(main, k) for k in ("MIN_LIQUIDITY_USD", "MIN_LP_LOCKED_PCT")}
    try:
        main.MIN_LIQUIDITY_USD = 12345.0
        r = asyncio.run(main.api_filters_group(JReq({"group": "liquidity", "enabled": False})))
        assert r.status == 200 and main.MIN_LIQUIDITY_USD == 0
        g = {x["id"]: x for x in json.loads(asyncio.run(main.api_filters(Req())).body)["groups"]}
        assert g["liquidity"]["enabled"] is False and g["market"]["enabled"] is True
        asyncio.run(main.api_filters_group(JReq({"group": "liquidity", "enabled": True})))
        assert main.MIN_LIQUIDITY_USD == 12345.0
        g = {x["id"]: x for x in json.loads(asyncio.run(main.api_filters(Req())).body)["groups"]}
        assert g["liquidity"]["enabled"] is True
        # ручное изменение выключенной группы делает снимок устаревшим
        asyncio.run(main.api_filters_group(JReq({"group": "liquidity", "enabled": False})))
        main.MIN_LIQUIDITY_USD = 777.0
        g = {x["id"]: x for x in json.loads(asyncio.run(main.api_filters(Req())).body)["groups"]}
        assert g["liquidity"]["enabled"] is True
        # ошибки
        assert asyncio.run(main.api_filters_group(JReq({"group": "nope", "enabled": False}))).status == 400
        assert asyncio.run(main.api_filters_group(JReq({"group": "liquidity", "enabled": "x"}))).status == 400
    finally:
        for k, v in saved.items():
            setattr(main, k, v)
        db._conn, db._path = old


def test_update_market_from_dexscreener_pairs():
    pair = {"baseToken": {"address": "MintA", "symbol": "AAA", "name": "A"}, "quoteToken": {"symbol": "SOL"},
            "pairAddress": "P1", "liquidity": {"usd": 1000}, "volume": {"m5": 50}, "txns": {"m5": {"buys": 3, "sells": 1}}}
    pool, inc = main.dex_pair_to_pool(pair)
    main.MARKET["updated"] = None
    main.update_market({"data": [pool]}, inc)
    try:
        assert main.MARKET["updated"] and main.MARKET["pools"] == 1 and main.MARKET["buys"] == 3
    finally:
        main.MARKET.update(updated=None, pools=0, buys=0.0, sells=0.0, volume_m5=0.0, avg_liq=0.0, top=[], words=[], narratives=[])
