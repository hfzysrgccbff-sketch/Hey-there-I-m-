# Phase 0: состояние проекта перед редизайном

Резервная точка: git-тег `backup-pre-redesign` (коммит main после PR #13). Откат: `git checkout backup-pre-redesign`.

## Стек (сохраняется)
Python 3.12, aiogram (бот) + aiohttp (API и Mini App), SQLite (WAL) с миграциями `migrations/*.sql`, один файл фронтенда `webapp/index.html` на чистом JS. Railway: один сервис, volume `/data`.

## Экраны Mini App (`#t_*`)
ov (Home), scanner, smart, coins, lab (Strategy Lab), wal, paper, sub, live, proto, set, ai, pf, x (X Translator), acct, admin.

## API
GET: `/healthz /api/state /api/i18n /api/smart /api/strategies /api/pnl /api/token /api/protocols /api/portfolio /api/sellability /api/profiles /api/admin /api/notify_profiles /api/settings_io /api/x/state`
POST: `/api/settings /api/preset /api/presets /api/paper /api/live /api/watch /api/wallets /api/blacklist /api/lang /api/subscription /api/users /api/axiom /api/strategies /api/profiles /api/admin /api/ai /api/notify_profiles /api/settings_io /api/x/{translate,accounts,save,settings,fetch}`

## Таблицы SQLite
kv, users, wallets, trades, watch, audit_log, api_errors, smart_events, early_buyers, token_hits, dev_tokens, dev_launches, alerts_log, alert_dedupe, subscriptions, scan_rejections, pool_flow_wallets, exec_quality, ohlcv_cache, ohlcv_fetch, flow_snapshots, scan_feed, x_accounts, x_posts.

## Baseline
252 теста проходят. Все 16 вкладок открываются на 390 px без ошибок JS и горизонтального переполнения (проверено в браузере). Деплой main на Railway: `/healthz` 200.

## Известные ограничения до редизайна
- Нет единой страницы Token Intelligence (есть `tokenAnalyzer` в модальном окне).
- Нет правил Advanced Alerts с AND/OR (есть `alerts_log`, `alert_dedupe` и настройки уведомлений).
- X: нет ленты по тикерам, перевода тредов, категорий аккаунтов; мониторинг требует `X_BEARER_TOKEN`.
- Нет `CHEAPDEV_API_KEY` на Railway, поэтому AI-функции там не работают.
- Живые данные сканера зависят от GeckoTerminal (частые 429, работает запасной Jupiter + DexScreener).
