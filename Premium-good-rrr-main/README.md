# -
## Additional Discovery / Risk commands

- `/top` — Solana token ranking by volume (scanner sample, with DexScreener latest-profile fallback).
- `/new` — latest Solana token profiles from DexScreener.
- `/risk <mint>` — DexScreener + RugCheck + Anti-Rug risk review; missing reports remain UNKNOWN.
- `/compare <mint1> <mint2>` — compares price, FDV, liquidity, volume and trading activity.
- `/digest` — concise market-sample and signal-statistics digest.
- `/gem <mint>` — runs the existing full analysis including Elite Gem Score.

All six commands are registered in Telegram's command menu and `/help`. New command responses and menu descriptions support `/lang ru` and `/lang en`.

## New discovery notifications

Use `/discover on` to opt in to meme-style cards for newly qualified tokens that pass the scanner's current filters. Each card includes a **Full analysis** button that runs the existing token analysis. Use `/discover off` to unsubscribe and `/discover status` to check the setting. Notifications are off by default; the subscription is stored in SQLite (`kv`) and survives bot restarts. Cards only display observed values; missing metrics are shown as `UNKNOWN`.
