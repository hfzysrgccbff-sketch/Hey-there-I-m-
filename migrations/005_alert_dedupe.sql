CREATE TABLE alert_dedupe (dedupe_key TEXT PRIMARY KEY, sent_at REAL NOT NULL);
CREATE INDEX alert_dedupe_sent_at ON alert_dedupe(sent_at);
