CREATE TABLE subscriptions (
  user_id TEXT PRIMARY KEY,
  plan TEXT NOT NULL DEFAULT 'free' CHECK(plan IN ('free','pro','elite')),
  expires_at TEXT,
  updated_at TEXT NOT NULL
);
CREATE INDEX subscriptions_expiry ON subscriptions(expires_at);
