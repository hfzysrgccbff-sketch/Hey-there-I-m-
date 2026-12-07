# Запуск DEGEN TERMINAL

## Локальный запуск

1. Нужен Python 3.12.
2. Создай виртуальное окружение и установи зависимости:
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
   pip install -r requirements.txt
   ```
3. Скопируй `.env.example` в `.env` и заполни минимум `BOT_TOKEN` и `OWNER_CHAT_ID`.
4. Для Mini App укажи публичный HTTPS `WEBAPP_URL`; для рыночных/кошельковых данных добавь доступный RPC (`SOLANA_RPC_URL`, `HELIUS_API_KEY` или `ALCHEMY_API_KEY`).
5. Сгенерируй ключ шифрования настроек кошелька:
   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
   Помести результат в `SOLANA_KEY_ENCRYPTION_KEY`. Не коммить `.env`.
6. Запусти `python main.py`. Для начала используй только Paper Trading.

## Railway / Docker

- Подключи репозиторий к Railway с Dockerfile builder.
- Создай persistent volume и смонтируй его в `/data`.
- Установи переменные из `.env.example` в Railway Variables; `.env` в архиве не хранится.
- Оставь `LIVE_TRADING_ALLOWED=false`.
- Используй одну реплику: SQLite и фоновые циклы рассчитаны на один экземпляр (`railway.toml`).
- Проверь `/healthz`, затем Telegram `/start`, `/help`, `/paper`, `/pnl_settings`.

## Безопасность

- Не передавай seed phrase или приватные ключи в чат, тикеты или логи.
- Не включай Live Trading до отдельного аудита кошелька, RPC, slippage, подтверждения транзакций и восстановления после сбоев.
- Если Live будет включаться отдельно, используй отдельный горячий кошелёк с небольшим лимитом средств.
- Никогда не используй демонстрационные цифры Blueprint как реальные рыночные или PnL-данные.

## Что проверить после запуска

- `/healthz` отвечает успешно.
- Бот отвечает на `/start` и `/help`; справка открывает разделы и страницы.
- Mini App открывается по HTTPS внутри Telegram.
- Paper-позиция открывается/закрывается, а комиссии и проскальзывание отражаются в результате.
- PnL settings сохраняются, `/pnl_preview` явно помечен DEMO, `/pnl_history` показывает сохранённые записи.
- Автоотправка карточки Paper PnL работает только после явного включения пользователем.

## Известные ограничения этой сборки

Полный Telegram runtime и production deployment не были подтверждены в среде подготовки архива: там отсутствовал `aiogram` и не было доступа к PyPI/Telegram/Solana RPC. Live PnL-карточки не подключены; Live execution остаётся выключенным по умолчанию. Смотрите `FINAL_QA_STATUS_RU.md`.
