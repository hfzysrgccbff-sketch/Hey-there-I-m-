-- Smart Money / flow: snapshots of observed buyers per token over time (inflow dynamics).
CREATE TABLE flow_snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  mint TEXT NOT NULL,
  ts TEXT NOT NULL,
  buyers TEXT NOT NULL,
  sellers TEXT NOT NULL,
  buy_txs INTEGER NOT NULL DEFAULT 0,
  sell_txs INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX flow_snapshots_mint_idx ON flow_snapshots(mint, ts)
