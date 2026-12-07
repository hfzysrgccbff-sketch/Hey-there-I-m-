CREATE TABLE IF NOT EXISTS alert_rules (id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL, name TEXT NOT NULL, logic TEXT NOT NULL DEFAULT 'AND', conditions TEXT NOT NULL, cooldown_min INTEGER NOT NULL DEFAULT 60, max_per_hour INTEGER NOT NULL DEFAULT 6, telegram INTEGER NOT NULL DEFAULT 1, enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS alert_rules_uid ON alert_rules(uid);
CREATE TABLE IF NOT EXISTS alert_rule_events (id INTEGER PRIMARY KEY AUTOINCREMENT, rule_id INTEGER NOT NULL, uid TEXT NOT NULL, mint TEXT NOT NULL, symbol TEXT, ts REAL NOT NULL, reasons TEXT NOT NULL, snapshot TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS alert_rule_events_rule ON alert_rule_events(rule_id, mint, ts);
CREATE INDEX IF NOT EXISTS alert_rule_events_uid ON alert_rule_events(uid, id DESC)
