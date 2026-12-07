import discovery

class FakeDB:
    values = {}
    @classmethod
    def kv_get(cls, key, default=None):
        return cls.values.get(key, default)
    @classmethod
    def kv_set(cls, key, value):
        cls.values[key] = value


def test_discovery_subscription_toggle_and_persistence():
    FakeDB.values = {}
    assert discovery.subscribers(FakeDB) == set()
    assert discovery.set_subscriber(FakeDB, 12345, True) is True
    assert "12345" in discovery.subscribers(FakeDB)
    assert discovery.set_subscriber(FakeDB, 12345, True) is False
    assert discovery.set_subscriber(FakeDB, 12345, False) is True
    assert "12345" not in discovery.subscribers(FakeDB)


def test_discovery_card_is_jpeg_and_handles_unknown_metrics():
    card = discovery.render_card({
        "name": "Test Token", "symbol": "TEST", "mint": "11111111111111111111111111111111",
        "price": None, "liquidity": None, "early": None, "metrics": {},
    })
    assert card[:3] == b"\xff\xd8\xff"
    assert len(card) > 10_000
