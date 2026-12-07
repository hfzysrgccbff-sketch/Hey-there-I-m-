CREATE TABLE IF NOT EXISTS scan_feed(
  mint TEXT PRIMARY KEY, name TEXT, symbol TEXT, url TEXT,
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
  age_minutes REAL, liquidity REAL, fdv_usd REAL, volume_5m REAL,
  buys_5m INTEGER, sells_5m INTEGER, price REAL, protocols TEXT,
  verdict TEXT NOT NULL DEFAULT 'NEW', reason TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_scan_feed_seen ON scan_feed(last_seen);
