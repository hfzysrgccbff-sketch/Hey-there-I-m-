# DEGEN TERMINAL — статус QA сборки

Дата: 06.12.2026

## Проверено в доступном окружении

- `python -m compileall -q .` — PASS.
- Извлечённый inline JavaScript из `webapp/index.html`: `node --check` — PASS.
- `pytest -q` по доступным тестовым модулям, не требующим импорта Telegram runtime — **136 passed**.
- Дополнительный модуль `test_entry.py`: 8 passed; один тест, импортирующий `main.py`, исключён из-за отсутствующей зависимости `aiogram`.
- PNL-карточки: 8 профильных тестов PASS (включены в общий прогон/предыдущую профильную проверку).
- `main.py`, `paper.py`, `pnl_card.py`, `test_pnl_trade_card.py` компилируются.

## Что не удалось подтвердить

- В среде отсутствует `aiogram`; Telegram bot runtime, реальные callback-и и API handlers не запускались.
- Внешняя сеть/PyPI недоступна, поэтому зависимости не устанавливались.
- Telegram API, Solana RPC, Jupiter, RugCheck и сторонние рыночные API не проходили live integration tests.
- Деплой в Railway/production не выполнялся.
- Реальные свопы не запускались. `LIVE_TRADING_ALLOWED=false` остаётся значением по умолчанию.

## Важные ограничения

- Автоматическая отправка PnL-карточки реализована для закрытия Paper-сделки. Live PnL-карточка намеренно не формируется до надёжного учёта подтверждённой транзакции и фактических net proceeds.
- QR-код на Solscan опционален: он появляется при установленной библиотеке `qrcode`; без неё карточка всё равно генерируется.
- Blueprint остаётся визуальным референсом, его demo-метрики не используются как реальные данные приложения.
- SQLite и существующие миграции сохранены; Firebase не добавлялся, поскольку архитектурного требования для замены/дублирования хранилища нет.

## Перед production

1. Установить `requirements.txt` в окружении с сетью.
2. Выполнить полный `pytest -q`, затем Telegram/API smoke tests с тестовым ботом.
3. Проверить Mini App в Telegram на iOS, Android и Desktop.
4. Настроить HTTPS, постоянный volume `/data`, `BOT_TOKEN`, `OWNER_CHAT_ID`, `WEBAPP_URL` и RPC.
5. Оставить `LIVE_TRADING_ALLOWED=false`, пока отдельно не завершён аудит Live execution.
