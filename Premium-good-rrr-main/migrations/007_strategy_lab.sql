-- Strategy Lab: candidates rejected by filters, retained for later outcome analysis.
CREATE TABLE scan_rejections (
  mint TEXT PRIMARY KEY,
  name TEXT NOT NULL DEFAULT '',
  symbol TEXT NOT NULL DEFAULT '',
  reason TEXT NOT NULL,
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  reject_price REAL,
  current_price REAL,
  peak_price REAL,
  liquidity REAL,
  age_minutes REAL,
  fdv_usd REAL,
  rejection_count INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX scan_rejections_last_seen ON scan_rejections(last_seen);
