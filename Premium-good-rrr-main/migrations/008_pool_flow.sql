-- Stage 4: observed wallet flow per token pool (recent transactions only; not a full holder list).
CREATE TABLE pool_flow_wallets (
  mint TEXT NOT NULL,
  wallet TEXT NOT NULL,
  buys INTEGER NOT NULL DEFAULT 0,
  sells INTEGER NOT NULL DEFAULT 0,
  first_slot INTEGER,
  last_slot INTEGER,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (mint, wallet)
);
CREATE INDEX pool_flow_wallet_idx ON pool_flow_wallets(wallet)
