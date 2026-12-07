# DEGEN TERMINAL — аудит исходных материалов

Дата аудита: 2026-12-06

## Исходные материалы

1. `solana-gem-hunter-main (2).zip` — основной проект.
2. `DEGEN_TERMINAL_VISUAL_BLUEPRINT(1).zip` — отдельный HTML-прототип и README.
3. `Solana-Gem-Hunter-PNL-Images-Pack.zip` — изображения для PNL.
4. Два загруженных изображения — визуальные референсы интерфейса и карточек.

## Архитектура основного проекта

- Backend: Python 3.12 target, aiogram 3.x, aiohttp.
- Frontend: Telegram Mini App, один `webapp/index.html`, vanilla JS/CSS.
- Storage: SQLite WAL, SQL migrations `001`–`017`.
- Deployment: Dockerfile + Railway config, один экземпляр и persistent volume `/data`.
- Trading: Paper Trading реализован отдельно в `paper.py`; Live Trading gated by `LIVE_TRADING_ALLOWED=false` по умолчанию.
- API включает health/state, scanner/token, smart money, portfolio, PNL, protocols, alerts/settings, paper/live и X translator.

## Сопоставление дизайна

В основном проекте уже присутствует DEGEN Terminal redesign в `webapp/index.html` и документация `REDESIGN_GUIDE_RU.md`. В нём есть мобильная нижняя навигация, Home hero, Scanner, Smart Money, Paper Terminal, Strategy Lab, Settings и PNL UI. Поэтому Blueprint не следует подменять им целиком: Blueprint — демонстрационный прототип, а основной Mini App уже связан с действующими API.

Blueprint README прямо предупреждает, что его цифры, токены, кошельки и PnL демонстрационные, а кнопки не исполняют реальные ордера и не обращаются к API.

## PNL — найденное состояние

Уже присутствуют:
- `pnl_card.py` — генерация JPEG-карточек на Pillow с уровнями результата и artwork.
- `pnl_analytics.py` — аналитика и CSV.
- `/pnl` — Telegram-команда для результата токена из сохранённого call/watchlist.
- `GET /api/pnl`, `/api/pnl/cards`, `/api/pnl/card`.
- Отдельные источники карточек call и закрытых Paper-позиций.
- Папки `pnl_cards/`, `pnl_meme_art/`, `pnl_images/` уже присутствуют в основном архиве.

Не обнаружены Telegram-команды `/pnl_history`, `/pnl_settings`, `/pnl_preview`. Текущая карточка не доказывает наличие всех полей из нового ТЗ (например, фактического entry/exit, вложенной USD/SOL прибыли, holding duration, QR/link и уникального Trade ID одновременно). Это требует отдельной разработки на основе реальной записи исполнения. Не следует заполнять эти поля фиктивными значениями.

## Firebase

В текущем проекте уже есть SQLite, миграции, пользовательские данные и сохранение истории. Firebase не является обязательной заменой существующей БД для заявленной архитектуры. Рекомендация аудита: сохранить SQLite для текущего продукта; Firebase рассматривать только при появлении отдельного требования к Firebase Auth/Firestore/Storage или синхронизации вне Telegram Mini App. Внедрять его без такого требования рискованно и дублирует хранилище.

## Проверки, выполненные в доступной среде

- `python -m compileall -q .` — успешно.
- Inline JavaScript в `webapp/index.html`: `node --check` — успешно.
- Частичный pytest-набор: 71 passed, 8 failed из-за отсутствующего `aiogram` при импорте `main.py`.
- Полный `pytest -q`: сборка тестов остановилась на 10 ошибках импорта `aiogram`.
- Установка `requirements.txt` не удалась: окружение не имеет сетевого доступа к PyPI.

## Блокеры полноценного runtime/production QA

1. Установить зависимости из `requirements.txt` в окружении с доступом к PyPI.
2. Запустить весь pytest-набор и исправить любые реальные регрессии, отличая их от dependency/import failures.
3. Запустить Mini App и Telegram bot с тестовым BOT_TOKEN/Telegram test account и реальным тестовым RPC/API доступом.
4. Проверить реальные endpoint-ответы от DexScreener/GeckoTerminal/RugCheck/Jupiter/Helius и поведение rate limits.
5. Проверить Telegram WebView на iOS/Android и desktop.
6. Для production нужны собственные секреты окружения, домен/HTTPS, Telegram bot и доступ к RPC/API. Приватный ключ кошелька не нужен для Paper Trading и не должен передаваться в чат.

## Security / trading guardrails

- Не запускать реальные свопы во время QA.
- Сохранить `LIVE_TRADING_ALLOWED=false`.
- Не переносить демонстрационные цифры из Blueprint в API или PNL.
- Не добавлять seed phrase/private key в `.env.example`, README или отчёты.

## Дополнение: UX команды /help (06.12.2026)

- Вместо единого длинного сообщения добавлена интерактивная справка по 7 разделам.
- Добавлены кнопки категорий и постраничная навигация.
- Поддержан прямой вызов `/help trading`, `/help pnl`, `/help discover` и остальных разделов.
- Все 49 команд из реестра `COMMANDS` распределены по разделам; проверка покрытия выполнена статически: пропусков нет.
- Описания берутся из существующего реестра команд и учитывают язык бота.

### Проверки после изменения

- `python -m py_compile *.py` — успешно.
- Статическая проверка покрытия справки — 49/49 команд.
- `pytest -q` — не стартовал на этапе collection для 10 модулей: в окружении отсутствует `aiogram` (`ModuleNotFoundError`). Это ограничение окружения, а не подтверждённый результат тестов.
