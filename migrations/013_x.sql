CREATE TABLE x_accounts (uid TEXT NOT NULL, handle TEXT NOT NULL, user_id TEXT, since_id TEXT, added_at TEXT NOT NULL, last_error TEXT, PRIMARY KEY (uid, handle));
CREATE TABLE x_posts (id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL, handle TEXT, tweet_id TEXT, url TEXT, original TEXT NOT NULL, translation TEXT, lang TEXT, sentiment TEXT, confidence INTEGER, result TEXT NOT NULL, saved INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE UNIQUE INDEX x_posts_tweet ON x_posts(uid, tweet_id) WHERE tweet_id IS NOT NULL;
CREATE INDEX x_posts_uid ON x_posts(uid, id DESC)
