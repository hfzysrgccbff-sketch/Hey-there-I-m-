CREATE TABLE IF NOT EXISTS scan_diagnostics(
 id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, mint TEXT NOT NULL,
 reason TEXT NOT NULL, mode TEXT NOT NULL DEFAULT 'unknown', age_minutes REAL,
 price REAL, liquidity REAL, volume_5m REAL, buys_5m INTEGER, sells_5m INTEGER,
 detail TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_scan_diagnostics_ts ON scan_diagnostics(ts);
CREATE INDEX IF NOT EXISTS idx_scan_diagnostics_reason_ts ON scan_diagnostics(reason,ts);
CREATE TABLE IF NOT EXISTS ai_proposals(
 id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, mode TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'PENDING', changes_json TEXT NOT NULL,
 rationale TEXT NOT NULL, evidence_json TEXT NOT NULL DEFAULT '{}', decided_at TEXT,
 applied_at TEXT, actor TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ai_proposals_status ON ai_proposals(status,created_at DESC);
CREATE TABLE IF NOT EXISTS ai_settings_history(
 id INTEGER PRIMARY KEY AUTOINCREMENT, proposal_id INTEGER, ts TEXT NOT NULL,
 mode TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
 before_json TEXT NOT NULL, after_json TEXT NOT NULL, detail TEXT DEFAULT ''
);
