CREATE TABLE exec_quality (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  side TEXT NOT NULL,
  mint TEXT NOT NULL,
  sig TEXT NOT NULL DEFAULT '',
  quoted REAL,
  actual REAL,
  slip_pct REAL,
  impact_pct REAL,
  slippage_bps INTEGER,
  note TEXT NOT NULL DEFAULT ''
)
