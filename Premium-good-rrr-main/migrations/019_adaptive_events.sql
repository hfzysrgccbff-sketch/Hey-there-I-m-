ALTER TABLE scan_diagnostics ADD COLUMN kind TEXT NOT NULL DEFAULT 'REJECTED';
CREATE INDEX IF NOT EXISTS idx_scan_diagnostics_kind_ts ON scan_diagnostics(kind,ts);
CREATE INDEX IF NOT EXISTS idx_scan_diagnostics_mode_ts ON scan_diagnostics(mode,ts)
