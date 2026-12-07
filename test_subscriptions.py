import sqlite3
from datetime import datetime, timedelta, timezone
import subscriptions


def conn():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.execute('CREATE TABLE subscriptions(user_id TEXT PRIMARY KEY, plan TEXT NOT NULL, expires_at TEXT, updated_at TEXT NOT NULL)')
    return c


def test_default_free_and_limits():
    c = conn()
    p = subscriptions.subscription_payload(c, '123')
    assert p['plan'] == 'free' and p['watch_limit'] == 10 and p['wallet_limit'] == 3
    assert not p['smart_money']


def test_set_pro_and_expiry():
    c = conn()
    subscriptions.set_subscription(c, '123', 'pro', days=30)
    p = subscriptions.subscription_payload(c, '123')
    assert p['plan'] == 'pro' and p['smart_money'] and p['watch_limit'] == 100
    assert p['expires_at']


def test_expired_plan_falls_back_to_free():
    c = conn()
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    c.execute('INSERT INTO subscriptions VALUES(?,?,?,?)', ('123', 'elite', past, past))
    assert subscriptions.subscription_payload(c, '123')['plan'] == 'free'


def test_invalid_plan_rejected():
    c = conn()
    try:
        subscriptions.set_subscription(c, '123', 'vip', days=30)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid plan accepted')
