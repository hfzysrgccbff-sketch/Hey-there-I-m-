import asyncio
import difflib
import hashlib
import html
import hmac
import json
import logging
import os
import re
import sys
import time
from urllib.parse import parse_qsl
from datetime import datetime, timedelta, timezone
from typing import Any

import adv
import quotes
import risk
import backtest
import candles
import advisor
import entry
import runner
import experiments
import filter_advice
import adaptive_ai
import live_audit
import execq
import flow
import api_limits
import dashboard as dashboard2
import db
import filter_groups
import intel
import wallet_intel as wintel
import pnl_analytics
import strategies
import intel2
import elite
import anti_rug as anti_rug2
import i18n
import llm
import ops
import portfolio
import paper
import trader
import secrets_store
import security
import subscriptions
import discovery
import strategy_lab
import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    BotCommand, BufferedInputFile, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp, Message, CallbackQuery, WebAppInfo,
)
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = (os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
OWNER_CHAT_ID = os.getenv("OWNER_CHAT_ID", "").strip()
SCAN_INTERVAL = int(os.getenv("SCAN_INTERVAL", "10"))
MIN_LIQUIDITY_USD = float(os.getenv("MIN_LIQUIDITY_USD", "3000"))
MIN_AGE_MINUTES = int(os.getenv("MIN_AGE_MINUTES", "2"))
MAX_AGE_HOURS = int(os.getenv("MAX_AGE_HOURS", "6"))
MIN_VOLUME_5M_USD = float(os.getenv("MIN_VOLUME_5M_USD", "1000"))
MIN_TXNS_5M = int(os.getenv("MIN_TXNS_5M", "15"))
MIN_NARRATIVE_SCORE = int(os.getenv("MIN_NARRATIVE_SCORE", "0"))
RUGCHECK_REQUIRED = os.getenv("RUGCHECK_REQUIRED", "true").lower() == "true"
# Флаги RugCheck уровня danger, которые не отклоняют токен сами: их порог задаётся числами в anti_rug
# (MAX_TOP1_PCT, MAX_TOP10_PCT, MIN_LP_LOCKED_PCT) и MIN_LIQUIDITY_USD. Пустое значение возвращает строгий режим.
RUGCHECK_IGNORE_FLAGS = {
    f.strip().lower()
    for f in os.getenv(
        "RUGCHECK_IGNORE_FLAGS",
        "Single holder ownership,Top 10 holders high ownership,High ownership,Low Liquidity",
    ).split(",")
    if f.strip()
}
# Anti-Rug и расширенные фильтры (меняются из панели)
MIN_MCAP_USD = 10000.0
MAX_MCAP_USD = 1e9
MIN_BUYERS_5M = 8
MAX_RISK_SCORE = 60
MAX_TOP1_PCT = 15.0
MAX_TOP10_PCT = 50.0
MIN_LP_LOCKED_PCT = 50.0
# Жёсткая защита реальных покупок: пропуск, если ликвидность можно вывести (LP не залочена/сожжена)
LIVE_MIN_LP_LOCKED_PCT = float(os.getenv("LIVE_MIN_LP_LOCKED_PCT", "50"))
# Аварийная продажа открытой live-позиции при резком выводе ликвидности
LIVE_EXIT_ON_LIQ_REMOVAL = os.getenv("LIVE_EXIT_ON_LIQ_REMOVAL", "true").lower() == "true"
BLOCK_AUTHORITIES = True
# Протоколы как в Axiom Discover Filters: (ключ, название, подстроки id DEX в GeckoTerminal/DexScreener).
# Один id DEX может скрывать несколько запусков (например meteora-dbc = Dynamic BC, Bags, Believe, Jupiter Studio),
# различить их по пулу нельзя: такой пул проходит, если включён любой из связанных протоколов.
PROTO_DEFS: list[tuple[str, str, tuple[str, ...]]] = [
    ("PUMP", "Pump", ("pump-fun", "pumpfun")), ("MAYHEM", "Mayhem", ("mayhem",)), ("STONKFUN", "Stonkfun", ("stonk",)),
    ("BONK", "Bonk", ()), ("BONKERS", "Bonkers", ("bonkers",)), ("BAGS", "Bags", ("bags",)), ("BELIEVE", "Believe", ("believe",)),
    ("JUPSTUDIO", "Jupiter Studio", ("jupiter-studio", "jup-studio")), ("MOONSHOT", "Moonshot", ("moonshot",)),
    ("PANGEA", "Pangea", ("pangea",)), ("SENDFUN", "Send.fun", ("send-fun", "sendfun")), ("HOSTILE", "Hostile", ("hostile",)),
    ("SENDFUN_AMM", "Send.fun AMM", ("send-fun-amm", "sendfun-amm")), ("SUGAR", "Sugar", ("sugar",)),
    ("RISERICH", "Rise Rich", ("rise",)), ("RISERICH2", "rise.rich v2", ()), ("PVEWIN", "pve.win", ("pve",)),
    ("VERTIGO", "Vertigo", ("vertigo",)), ("SURGE", "Surge", ("surge",)), ("SOAR", "Soar", ("soar",)),
    ("PRINTR", "Printr", ("printr",)), ("DAOSFUN", "Daos.fun", ("daos",)), ("CANDLE", "Candle", ("candle",)),
    ("METADAO", "MetaDAO", ("metadao",)), ("MOONIT", "Moonit", ("moonit",)), ("WAVEBREAK", "Wavebreak", ("wavebreak",)),
    ("HEAVEN", "Heaven", ("heaven",)), ("BOOP", "Boop", ("boop",)), ("FLOAT", "Float", ("float",)),
    ("LAUNCHLAB", "LaunchLab", ("launchlab",)), ("DBC", "Dynamic BC", ("dbc", "dynamic-bonding")),
    ("PUMP_AMM", "Pump AMM", ("pumpswap",)), ("RAYDIUM_V4", "Raydium V4", ()), ("RAYDIUM_CPMM", "Raydium CPMM", ("raydium-cp",)),
    ("RAYDIUM_CLMM", "Raydium CLMM", ("raydium-clmm",)), ("PANCAKE", "PancakeSwap CLMM", ("pancake",)),
    ("METEORA_V1", "Meteora AMM V1", ()), ("METEORA_V2", "Meteora AMM V2", ("damm-v2", "damm_v2")),
    ("METEORA_DLMM", "Meteora DLMM", ()), ("ORCA", "Orca", ("orca",)), ("OTHER", "Прочие протоколы", ()),
]
PROTO_KEYS = tuple("PROTO_" + k for k, _, _ in PROTO_DEFS)
for _pk in PROTO_KEYS:
    globals()[_pk] = True
# id DEX, который соответствует нескольким протоколам сразу: подстрока -> ключи (проверяется после точных правил)
PROTO_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("pump-fun", ("PUMP", "MAYHEM")), ("pumpfun", ("PUMP", "MAYHEM")),
    ("launchlab", ("LAUNCHLAB", "BONK", "BONKERS")),
    ("dbc", ("DBC", "BAGS", "BELIEVE", "JUPSTUDIO")), ("dynamic-bonding", ("DBC", "BAGS", "BELIEVE", "JUPSTUDIO")),
    ("damm", ("METEORA_V1",)), ("meteora", ("METEORA_DLMM", "METEORA_V1")),
    ("raydium", ("RAYDIUM_V4",)), ("rise", ("RISERICH", "RISERICH2")), ("moonshot", ("MOONSHOT", "MOONIT")),
    ("send-fun", ("SENDFUN", "SENDFUN_AMM")), ("sendfun", ("SENDFUN", "SENDFUN_AMM")),
)
BLOCK_BUNDLES = True
BLOCK_DUPLICATES = True
MIN_EARLY_SCORE = 30
TP1_PCT = 50.0
TP2_PCT = 100.0
TP3_PCT = 200.0
SL_PCT = 30.0
WATCH_ALERT_PCT = 10.0

# Реальное время для кошельков: любой Solana RPC (например Helius). Без него работает только сравнение снимков RugCheck.
HELIUS_API_KEY = os.getenv("HELIUS_API_KEY", "").strip()
ALCHEMY_API_KEY = os.getenv("ALCHEMY_API_KEY", "").strip()
# Приоритет: явный SOLANA_RPC_URL, затем Alchemy, затем Helius
SOLANA_RPC_URL = os.getenv("SOLANA_RPC_URL", "").strip() or (
    f"https://solana-mainnet.g.alchemy.com/v2/{ALCHEMY_API_KEY}" if ALCHEMY_API_KEY else
    f"https://mainnet.helius-rpc.com/?api-key={HELIUS_API_KEY}" if HELIUS_API_KEY else "")
WALLET_POLL_SEC = max(15, int(os.getenv("WALLET_POLL_SEC", "45")))
WALLET_LAST: dict[str, str] = {}
STABLE_MINTS = {
    "So11111111111111111111111111111111111111112",
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",
}

WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()
if not WEBAPP_URL and os.getenv("RAILWAY_PUBLIC_DOMAIN"):
    WEBAPP_URL = "https://" + os.environ["RAILWAY_PUBLIC_DOMAIN"]
PORT = int(os.getenv("PORT", "8080"))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Для постоянного хранения на Railway смонтируй volume и задай DATA_DIR на его путь
DATA_DIR = os.getenv("DATA_DIR", BASE_DIR)
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
TRADES_FILE = os.path.join(DATA_DIR, "trades.json")

# Настройки, доступные в мини-приложении: имя -> (тип, мин, макс, подпись)
SETTING_SPECS: dict[str, tuple] = {
    "SCAN_ENABLED": ("bool", None, None, "Сканирование включено"),
    "SCAN_INTERVAL": ("int", 2, 3600, "Интервал сканирования, сек."),
    "MIN_LIQUIDITY_USD": ("float", 0, 1e9, "Мин. ликвидность, $"),
    "MIN_AGE_MINUTES": ("int", 0, 100000, "Мин. возраст пары, мин."),
    "MAX_AGE_HOURS": ("int", 1, 10000, "Макс. возраст пары, ч."),
    "MIN_VOLUME_5M_USD": ("float", 0, 1e9, "Мин. объём за 5 мин, $"),
    "MIN_TXNS_5M": ("int", 0, 100000, "Мин. сделок за 5 мин"),
    "MIN_NARRATIVE_SCORE": ("int", 0, 100, "Мин. narrative score"),
    "RUGCHECK_REQUIRED": ("bool", None, None, "RugCheck обязателен"),
    "MIN_MCAP_USD": ("float", 0, 1e12, "Мин. капитализация (FDV), $"),
    "MAX_MCAP_USD": ("float", 0, 1e12, "Макс. капитализация (FDV), $"),
    "MIN_BUYERS_5M": ("int", 0, 100000, "Мин. покупок за 5 мин"),
    "MAX_RISK_SCORE": ("int", 0, 100, "Макс. риск RugCheck (0-100)"),
    "MAX_TOP1_PCT": ("float", 0, 100, "Макс. доля топ-1 холдера, %"),
    "MAX_TOP10_PCT": ("float", 0, 100, "Макс. доля топ-10 холдеров, %"),
    "MIN_LP_LOCKED_PCT": ("float", 0, 100, "Мин. залоченная ликвидность, %"),
    "BLOCK_AUTHORITIES": ("bool", None, None, "Отсекать mint/freeze authority (honeypot)"),
    "BLOCK_BUNDLES": ("bool", None, None, "Отсекать бандлы / инсайдеров"),
    "BLOCK_DUPLICATES": ("bool", None, None, "Отсекать копии известных токенов"),
    "MIN_EARLY_SCORE": ("int", 0, 100, "Мин. Early score (0 = выкл.)"),
    "TP1_PCT": ("float", 1, 100000, "TP1, % от цены входа"),
    "TP2_PCT": ("float", 1, 100000, "TP2, %"),
    "TP3_PCT": ("float", 1, 100000, "TP3, %"),
    "SL_PCT": ("float", 1, 99, "Stop Loss, %"),
    "INTEL_ENABLED": ("bool", None, None, "Модули анализа (снайперы, продажа, объём и др.)"),
    "BLOCK_SELL_RISK": ("bool", None, None, "Отсекать токены с признаками невозможной продажи (RISK)"),
    "BLOCK_WASH": ("bool", None, None, "Отсекать токены с признаками Wash Trading (RISK)"),
    "WATCH_ALERT_PCT": ("float", 1, 1000, "Алерт watchlist при движении, %"),
    "DEV_TRACK_TX": ("bool", None, None, "Слежка за девами: транзакции (покупки/продажи дев-кошельков)"),
    "SMART_TRACK_TX": ("bool", None, None, "Умные кошельки: алерты о покупках/продажах (не дев-кошельки)"),
    "DEV_TRACK_LAUNCHES": ("bool", None, None, "Слежка за девами: запуск новых токенов"),
    "SMART_MIN_USD": ("float", 0, 10000000, "Умные кошельки: не слать алерт, если сделка меньше, USD (0 = все; без цены алерт идёт)"),
    "DUP_ADVANCED": ("bool", None, None, "Advanced Duplicate Detection (название, тикер, картинка, соцсети)"),
    "BLOCK_DUP_STRONG": ("bool", None, None, "Отсекать копии с совпадением картинки/соцсетей (RISK)"),
    "MIN_UNIFIED_SCORE": ("int", 0, 100, "Мин. Unified Score (0 = выкл.; UNKNOWN не проходит)"),
    "DQ_ALERTS": ("bool", None, None, "Data Quality Monitor: алерты о сбоях источников"),
    "TRAIL_PCT": ("float", 0, 90, "Trailing Stop: после TP1 выход при откате от пика, % (0 = выкл.)"),
    "REPORT_DAILY": ("bool", None, None, "Отчёт за день в 00:00 (по времени бота)"),
    "REPORT_WEEKLY": ("bool", None, None, "Отчёт за неделю по понедельникам в 00:00"),
    "COPY_SMART": ("bool", None, None, "Copy-trade: paper-вход вслед за покупкой умного кошелька"),
    "WATCH_TRADE_USD": ("float", 0, 1e9, "Watchlist: алерт о крупной сделке от, $ (0 = выкл.)"),
    "EXIT_ON_LIQ_REMOVAL": ("bool", None, None, "Авто-выход: при выводе ликвидности сразу закрыть сделку полностью"),
    "EXIT_ON_DEV_SELL": ("bool", None, None, "Авто-выход: при продаже дева сразу закрыть сделку полностью"),
    "ALERT_SMART_BUY": ("bool", None, None, "Advanced Alerts: покупки Smart Money"),
    "ALERT_DEV_SELL": ("bool", None, None, "Advanced Alerts: продажи Dev"),
    "ALERT_SNIPERS": ("bool", None, None, "Advanced Alerts: снайперы в новом сигнале"),
    "ALERT_BREAKOUT": ("bool", None, None, "Advanced Alerts: пробои"),
    "ALERT_LIQ_REMOVAL": ("bool", None, None, "Advanced Alerts: вывод ликвидности"),
    "ALERT_RUG_THREAT": ("bool", None, None, "Advanced Alerts: угроза Rug Pull (2+ признака)"),
    "ALERT_ANTI_RUG": ("bool", None, None, "Elite: Anti-Rug 2.0 обнаружил высокий риск"),
    "WATCH_LIQ_ALERTS": ("bool", None, None, "Watchlist 2.0: алерты при изменении ликвидности (5/10/20/30/50%)"),
    "PAPER_ENABLED": ("bool", None, None, "Paper Trading 2.0: виртуальная торговля сигналами"),
    "PAPER_POSITION_USD": ("float", 1, 1e7, "Paper: размер позиции, $"),
    "PAPER_FEE_PCT": ("float", 0, 20, "Paper: комиссия за сторону, %"),
    "PAPER_SLIPPAGE_PCT": ("float", 0, 50, "Paper: базовое проскальзывание, % (плюс влияние размера на пул)"),
    "PAPER_TP1_SELL_PCT": ("float", 0, 100, "Paper: доля позиции к продаже на TP1, %"),
    "PAPER_TP2_SELL_PCT": ("float", 0, 100, "Paper: доля позиции к продаже на TP2, %"),
    "RISK_KILL_SWITCH": ("bool", None, None, "Риск: аварийная остановка новых Paper-входов"),
    "RISK_MAX_POSITIONS": ("float", 0, 1000, "Риск: макс. открытых Paper-позиций (0 = без лимита)"),
    "RISK_MAX_EXPOSURE_PCT": ("float", 0, 1000, "Риск: макс. экспозиция, % капитала (0 = без лимита)"),
    "RISK_DAILY_LOSS_PCT": ("float", 0, 100, "Риск: дневной лимит убытка, % стартового капитала (0 = выкл.)"),
    "RISK_MAX_CORRELATED": ("float", 0, 100, "Риск: макс. открытых позиций с общими покупателями (0 = выкл.; нужны данные /flow)"),
    "RISK_MAX_POSITION_PCT": ("float", 0, 100, "Риск: макс. размер одной позиции, % капитала (концентрация, 0 = выкл.)"),
    "RISK_MAX_TRADE_RISK_PCT": ("float", 0, 100, "Риск: макс. потеря на сделку при Stop Loss, % капитала (0 = выкл.)"),
}
SETTING_SPECS.update({"PROTO_" + k: ("bool", None, None, "Протокол: " + n) for k, n, _ in PROTO_DEFS})
SCAN_ENABLED = True
ALERT_SMART_BUY = ALERT_DEV_SELL = ALERT_SNIPERS = ALERT_BREAKOUT = ALERT_LIQ_REMOVAL = ALERT_RUG_THREAT = ALERT_ANTI_RUG = True
WATCH_LIQ_ALERTS = True
EXIT_ON_LIQ_REMOVAL = EXIT_ON_DEV_SELL = True
TRAIL_PCT = 0.0
REPORT_DAILY = REPORT_WEEKLY = COPY_SMART = False
WATCH_TRADE_USD = 0.0
ALERT_SENT: dict[str, float] = {}
THREAT_FLAGS: dict[str, dict[str, float]] = {}
MARKET_VOL_HIST: list[float] = []
SOL_CACHE: dict = {"ts": 0.0, "h1": None, "h24": None}
INTEL_ENABLED = True
BLOCK_SELL_RISK = True
BLOCK_WASH = False
DEV_TRACK_TX = True
SMART_TRACK_TX = True
SMART_MIN_USD = 0.0
DEV_TRACK_LAUNCHES = True
DUP_ADVANCED = True
BLOCK_DUP_STRONG = False
MIN_UNIFIED_SCORE = 0
DQ_ALERTS = True
PAPER_ENABLED = True
PAPER_START_USD = float(os.getenv("PAPER_START_USD", "1000"))
PAPER_POSITION_USD = 50.0
PAPER_FEE_PCT = 0.5
PAPER_SLIPPAGE_PCT = 1.0
PAPER_TP1_SELL_PCT = 40.0
PAPER_TP2_SELL_PCT = 30.0
RISK_KILL_SWITCH = False
RISK_MAX_POSITIONS = RISK_MAX_EXPOSURE_PCT = RISK_DAILY_LOSS_PCT = RISK_MAX_CORRELATED = RISK_MAX_POSITION_PCT = RISK_MAX_TRADE_RISK_PCT = 0.0  # 0 = выключено, поведение прежнее
DQ = intel2.DataQuality()
DQ_ALERTED: dict[str, float] = {}
# Подключение Axiom: хранится на сервере, наружу отдаётся только в замаскированном виде
AXIOM: dict[str, str] = {"username": "", "token": ""}
# Пользователи, которым владелец разрешил пользоваться ботом: chat_id -> подпись
USERS: dict[str, str] = {}
SAVED_WALLETS = False  # True, если список кошельков уже сохранён в settings.json

GECKO_URL = "https://api.geckoterminal.com/api/v2/networks/solana/new_pools"
DEX_TOKEN_URL = "https://api.dexscreener.com/tokens/v1/solana/"
RUGCHECK_REPORT_URL = "https://api.rugcheck.xyz/v1/tokens/{}/report"
RUGCHECK_URL = "https://api.rugcheck.xyz/v1/tokens/{}/report/summary"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
log = logging.getLogger("solana-gem-hunter")


class _RedactFilter(logging.Filter):
    """Вырезает токены/ключи из любых логов (в т.ч. URL с api-key и bot-токены)."""
    _PATTERNS = [
        re.compile(r"bot\d{6,}:[A-Za-z0-9_-]{20,}"),
        re.compile(r"(?i)(api[-_]?key|token|secret|private[-_]?key|x-init-data)(=|:\s*|\"\s*:\s*\")[^\s&\"',}]+"),
        re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{64,90}\b"),  # base58 приватные ключи Solana
    ]

    def filter(self, record):
        try:
            msg = record.getMessage()
            for pat in self._PATTERNS:
                msg = pat.sub(lambda m: (m.group(1) + m.group(2) if m.lastindex and m.lastindex >= 2 else "") + "[REDACTED]", msg)
            record.msg, record.args = msg, ()
        except Exception:
            pass
        return True


for _h in logging.getLogger().handlers:
    _h.addFilter(_RedactFilter())

bot: Bot | None = None
dp = Dispatcher()
http: aiohttp.ClientSession | None = None
# GeckoTerminal public API: conservatively pace requests and share 429 cooldown across all callers.
GECKO_LIMITER = api_limits.AsyncRateLimiter(min_interval=float(os.getenv("GECKO_MIN_INTERVAL", "4.5")))
seen_pool_ids: set[str] = set()
GECKO_MULTI_URL = "https://api.geckoterminal.com/api/v2/networks/solana/pools/multi/{}"
PENDING_POOLS: dict[str, tuple[str, str | None]] = {}  # id пула -> (адрес, время создания)
PENDING_MAX_MINUTES = 45   # сколько минут новый пул перепроверяется, пока не пройдёт дешёвые фильтры
PENDING_BATCH = 30         # адресов в одном запросе pools/multi
JUP_RECENT_URL = "https://lite-api.jup.ag/tokens/v2/recent"
PENDING_MINTS: dict[str, str | None] = {}  # запасной источник: mint -> время создания
DONE_MINTS: set[str] = set()
# Отслеживаемые сигналы: mint -> данные о находке (в памяти, сбрасывается при рестарте)
tracked: dict[str, dict] = {}
GAIN_STEPS = [25, 50, 100, 200, 500, 1000, 2000]
TRACK_HOURS = 24
# История сигналов (Trade Tracker) и избранные монеты (Watchlist); хранятся в trades.json
TRADES: list[dict] = []
WATCH: dict[str, dict] = {}  # избранное владельца
USER_WATCH: dict[str, dict[str, dict]] = {}  # избранное остальных пользователей: chat_id -> {mint: данные}
# Личные настройки пользователей (не владельца): chat_id -> {ключ: значение}
FILTER_KEYS = (
    "MIN_LIQUIDITY_USD", "MIN_AGE_MINUTES", "MAX_AGE_HOURS", "MIN_VOLUME_5M_USD", "MIN_TXNS_5M", "MIN_NARRATIVE_SCORE",
    "RUGCHECK_REQUIRED", "MIN_MCAP_USD", "MAX_MCAP_USD", "MIN_BUYERS_5M", "MAX_RISK_SCORE", "MAX_TOP1_PCT", "MAX_TOP10_PCT",
    "MIN_LP_LOCKED_PCT", "BLOCK_AUTHORITIES", "BLOCK_BUNDLES", "BLOCK_DUPLICATES", "MIN_EARLY_SCORE", "BLOCK_SELL_RISK",
    "BLOCK_WASH", "BLOCK_DUP_STRONG", "MIN_UNIFIED_SCORE")+PROTO_KEYS
PER_USER_KEYS = FILTER_KEYS + (
    "EXIT_ON_LIQ_REMOVAL", "EXIT_ON_DEV_SELL", "TRAIL_PCT", "REPORT_DAILY", "REPORT_WEEKLY", "COPY_SMART", "WATCH_TRADE_USD",
    "ALERT_SMART_BUY", "ALERT_DEV_SELL", "ALERT_SNIPERS", "ALERT_BREAKOUT", "ALERT_LIQ_REMOVAL", "ALERT_RUG_THREAT", "ALERT_ANTI_RUG",
    "DQ_ALERTS", "WATCH_ALERT_PCT", "WATCH_LIQ_ALERTS",
    "TP1_PCT", "TP2_PCT", "TP3_PCT", "SL_PCT", "DEV_TRACK_TX", "SMART_TRACK_TX", "SMART_MIN_USD", "DEV_TRACK_LAUNCHES",
    "PAPER_ENABLED", "PAPER_POSITION_USD", "PAPER_FEE_PCT", "PAPER_SLIPPAGE_PCT", "PAPER_TP1_SELL_PCT", "PAPER_TP2_SELL_PCT",
    "RISK_KILL_SWITCH", "RISK_MAX_POSITIONS", "RISK_MAX_EXPOSURE_PCT", "RISK_DAILY_LOSS_PCT", "RISK_MAX_CORRELATED",
    "RISK_MAX_POSITION_PCT", "RISK_MAX_TRADE_RISK_PCT")
USER_SETTINGS: dict[str, dict] = {}
USER_DEFAULTS = {k: globals()[k] for k in PER_USER_KEYS}  # значения до загрузки сохранённых настроек

PRESETS: dict[str, dict] = {
    # Агро: рискованные сделки, ранние раннеры. Пары от первой минуты, низкий порог ликвидности/объёма,
    # мягкие лимиты холдеров и LP (у bonding curve LP нет). Защита от honeypot (authority, невозможная продажа) остаётся.
    "aggro": {
        "MIN_AGE_MINUTES": 0, "MAX_AGE_HOURS": 1, "MIN_LIQUIDITY_USD": 2000, "MIN_VOLUME_5M_USD": 500, "MIN_TXNS_5M": 8,
        "MIN_BUYERS_5M": 4, "MIN_MCAP_USD": 4000, "MAX_MCAP_USD": 400000, "MIN_NARRATIVE_SCORE": 0, "RUGCHECK_REQUIRED": False,
        "MAX_RISK_SCORE": 85, "MAX_TOP1_PCT": 30, "MAX_TOP10_PCT": 75, "MIN_LP_LOCKED_PCT": 0,
        "BLOCK_AUTHORITIES": True, "BLOCK_BUNDLES": False, "BLOCK_DUPLICATES": True, "MIN_EARLY_SCORE": 40,
        "BLOCK_SELL_RISK": True, "BLOCK_WASH": False, "BLOCK_DUP_STRONG": False, "MIN_UNIFIED_SCORE": 0,
        "TP1_PCT": 40, "TP2_PCT": 100, "TP3_PCT": 300, "SL_PCT": 35,
    },
    # Классик: поиск гемов. Пары постарше с подтверждённой ликвидностью и объёмом, строгий Anti-Rug,
    # умеренные цели и стоп.
    "classic": {
        "MIN_AGE_MINUTES": 15, "MAX_AGE_HOURS": 24, "MIN_LIQUIDITY_USD": 10000, "MIN_VOLUME_5M_USD": 2000, "MIN_TXNS_5M": 25,
        "MIN_BUYERS_5M": 12, "MIN_MCAP_USD": 30000, "MAX_MCAP_USD": 5000000, "MIN_NARRATIVE_SCORE": 0, "RUGCHECK_REQUIRED": True,
        "MAX_RISK_SCORE": 50, "MAX_TOP1_PCT": 12, "MAX_TOP10_PCT": 45, "MIN_LP_LOCKED_PCT": 70,
        "BLOCK_AUTHORITIES": True, "BLOCK_BUNDLES": True, "BLOCK_DUPLICATES": True, "MIN_EARLY_SCORE": 30,
        "BLOCK_SELL_RISK": True, "BLOCK_WASH": True, "BLOCK_DUP_STRONG": True, "MIN_UNIFIED_SCORE": 55,
        "TP1_PCT": 50, "TP2_PCT": 100, "TP3_PCT": 200, "SL_PCT": 25,
    },
}
PRESET_LABEL = {"aggro": "🔥 Агро", "classic": "💎 Классик"}
PRESET_OF: dict[str, str] = {}

def load_base_settings() -> None:
    """Базовые настройки для всех: при первом запуске снимок настроек владельца (после загрузки сохранённых), дальше из базы.
    Режимы Агро/Классик, отредактированные владельцем (/mode save), тоже хранятся в базе и не сбрасываются деплоем."""
    base = db.kv_get("user_defaults")
    if not base:
        base = {k: globals()[k] for k in PER_USER_KEYS}
        db.kv_set("user_defaults", base)
    for k, v in base.items():
        if k in USER_DEFAULTS:
            USER_DEFAULTS[k] = v
    for name, vals in (db.kv_get("preset_values") or {}).items():
        if name in PRESETS and isinstance(vals, dict):
            PRESETS[name].update({k: v for k, v in vals.items() if k in SETTING_SPECS})

def snapshot_filters(uid: Any) -> dict:
    return {k: uset(uid, k) for k in FILTER_KEYS if not k.startswith("PROTO_")} | \
           {k: uset(uid, k) for k in ("TP1_PCT", "TP2_PCT", "TP3_PCT", "SL_PCT")}

def apply_preset(uid: Any, name: str) -> None:
    """Применяет набор настроек к фильтрам пользователя (протоколы и кошельки не меняются)."""
    if name not in PRESETS:
        raise ValueError("Режим: aggro или classic")
    for k, v in PRESETS[name].items():
        if is_owner(uid):
            globals()[k] = v
        else:
            USER_SETTINGS.setdefault(str(uid), {})[k] = v
    PRESET_OF[str(uid)] = name
    db.kv_set("presets", PRESET_OF)
    save_settings()
    _apply_notify_profile(uid, name)
    db.audit("owner" if is_owner(uid) else str(uid), "preset", name)

def wl(uid: Any) -> dict[str, dict]:
    """Избранное конкретного пользователя."""
    return WATCH if is_owner(uid) else USER_WATCH.setdefault(str(uid), {})

USER_WALLETS: dict[str, dict[str, str]] = {}  # личные списки кошельков остальных пользователей

def wallets_of(uid: Any) -> dict[str, str]:
    return WALLETS if is_owner(uid) else USER_WALLETS.setdefault(str(uid), {})

def scan_cfg(uid: Any) -> dict:
    """Фильтры сканера пользователя и его кошельки (ключ _W)."""
    c = {k: uset(uid, k) for k in FILTER_KEYS}
    c["_W"] = wallets_of(uid)
    c["_MODE"] = adaptive_ai.mode_of_filters(c.get("MAX_AGE_HOURS"))  # runner | classic по фильтрам пользователя
    return c

def set_user_setting(uid: Any, key: str, value: Any) -> None:
    if is_owner(uid):
        globals()[key] = value
    else:
        USER_SETTINGS.setdefault(str(uid), {})[key] = value
    save_settings()

def my_trade(t: dict, uid: Any) -> bool:
    r = t.get("recipients")
    return r is None or str(uid) in r

def realized_pct(t: dict, uid: Any, exit_pct: float, hits: list) -> float:
    """Итог закрытой сделки с учётом частичных фиксаций на TP1/TP2: берётся результат paper-позиции (после комиссий),
    а если её нет, считается по долям продажи. Раньше учитывалась только цена выхода остатка, из-за чего сделка
    с двумя тейками и выходом по ликвидности в минус показывалась убыточной."""
    pos = paper_pos(t, uid)
    if pos and pos.get("status") == "closed" and pos.get("reason") != "RESET" and pos.get("size"):
        return number(pos.get("pnl_pct"))
    tp1, tp2 = number(uset(uid, "TP1_PCT")), number(uset(uid, "TP2_PCT"))
    f1 = min(max(number(uset(uid, "PAPER_TP1_SELL_PCT")) / 100, 0.0), 1.0) if tp1 in hits else 0.0
    f2 = min(max(number(uset(uid, "PAPER_TP2_SELL_PCT")) / 100, 0.0), 1.0 - f1) if tp2 in hits else 0.0
    return f1 * tp1 + f2 * tp2 + (1.0 - f1 - f2) * exit_pct

def user_view(t: dict, uid: Any) -> tuple[str, float]:
    """Статус и результат сделки с точки зрения пользователя (у каждого свои TP/SL)."""
    us = (t.get("u") or {}).get(str(uid))
    if us is None:
        if t.get("status", "open") == "open":
            return "open", number(t.get("last_pct"))
        return "closed", round(realized_pct(t, uid, number(t.get("exit_pct")), list(t.get("hits") or [])), 1)
    if us.get("closed"):
        return "closed", round(realized_pct(t, uid, number(us.get("exit_pct")), list(us.get("hits") or [])), 1)
    return "open", number(t.get("last_pct"))

def uset(uid: Any, key: str) -> Any:
    """Значение личной настройки: у владельца глобальная, у остальных своя или значение по умолчанию."""
    if is_owner(uid):
        return globals()[key]
    return USER_SETTINGS.get(str(uid), {}).get(key, USER_DEFAULTS[key])
# Обзор рынка по последним просканированным парам
MARKET: dict = {"state": None, "buys": 0.0, "sells": 0.0, "updated": None, "pools": 0, "volume_m5": 0.0, "avg_liq": 0.0, "top": [], "words": [], "narratives": []}
RUG_CACHE: dict[str, tuple[float, dict]] = {}

# Простая эвристика по ключевым словам, а не полноценный анализ трендов.
NARRATIVE_KEYWORDS = {
    "ai": 16, "agent": 14, "robot": 10, "meme": 8, "pepe": 8,
    "dog": 5, "cat": 5, "trump": 8, "politics": 8, "gaming": 8,
    "game": 6, "depin": 12, "infra": 8, "solana": 4, "community": 5,
    "viral": 8, "elon": 8, "mascot": 5,
}

def load_saved_settings() -> None:
    global AXIOM, SAVED_WALLETS
    migrate_legacy_files()
    for key, value in (db.kv_get("settings") or {}).items():
        try:
            apply_setting(key, value)
        except ValueError:
            pass
    ax = db.kv_get("axiom") or {}
    saved_token = str(ax.get("token", ""))
    try:
        token = secrets_store.decrypt_secret(saved_token) if saved_token else ""
    except RuntimeError:
        # Legacy plaintext tokens are deliberately not loaded into memory.
        log.warning("Axiom token was not loaded: encrypted storage is required; reconnect it in the owner panel")
        token = ""
    AXIOM = {"username": str(ax.get("username", "")), "token": token}
    USERS.update(db.load_users())
    STATS_RESET.update(db.kv_get("stats_reset") or {})
    load_base_settings()
    PRESET_OF.update(db.kv_get("presets") or {})
    PROFILES.update(db.kv_get("profiles") or {})
    USER_SETTINGS.update(db.kv_get("user_settings") or {})
    USER_WALLETS.update(db.kv_get("user_wallets") or {})
    if db.kv_get("wallets_saved"):
        SAVED_WALLETS = True
        WALLETS.clear()
        WALLETS.update(db.load_wallets())

def save_settings() -> None:
    db.kv_set("settings", current_settings())
    encrypted_axiom_token = ""
    if AXIOM.get("token"):
        try:
            encrypted_axiom_token = secrets_store.encrypt_secret(AXIOM["token"])
        except RuntimeError:
            # Do not fall back to plaintext. Other non-secret settings may still be saved.
            log.error("Axiom token is active but not persisted: configure SOLANA_KEY_ENCRYPTION_KEY")
    db.kv_set("axiom", {"username": AXIOM.get("username", ""), "token": encrypted_axiom_token})
    db.replace_users(USERS)
    db.kv_set("user_settings", USER_SETTINGS)
    db.kv_set("user_wallets", USER_WALLETS)
    db.replace_wallets(WALLETS)
    db.kv_set("wallets_saved", True)

def migrate_legacy_files() -> None:
    """Однократный импорт settings.json / trades.json из прежней версии в базу."""
    if db.kv_get("legacy_imported"):
        return
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        db.kv_set("settings", data.get("settings") or {})
        db.kv_set("axiom", data.get("axiom") or {})
        db.replace_users({str(k): str(v) for k, v in (data.get("users") or {}).items()})
        if isinstance(data.get("wallets"), dict):
            db.replace_wallets({str(k): str(v) for k, v in data["wallets"].items()})
            db.kv_set("wallets_saved", True)
    except (FileNotFoundError, ValueError):
        pass
    try:
        with open(TRADES_FILE, encoding="utf-8") as f:
            data = json.load(f)
        db.save_trades([t for t in data.get("trades", []) if isinstance(t, dict)], data.get("watch") or {})
    except (FileNotFoundError, ValueError):
        pass
    db.kv_set("legacy_imported", True)

def current_settings() -> dict:
    return {key: globals()[key] for key in SETTING_SPECS}

def apply_setting(key: str, value: Any) -> None:
    if key not in SETTING_SPECS:
        raise ValueError(f"Неизвестная настройка: {key}")
    kind, lo, hi, _ = SETTING_SPECS[key]
    if kind == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{key}: ожидается true/false")
        globals()[key] = value
        return
    try:
        num = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{key}: ожидается число")
    if num != num or not lo <= num <= hi:
        raise ValueError(f"{key}: допустимо от {lo:g} до {hi:g}")
    globals()[key] = int(num) if kind == "int" else num

def mask(token: str) -> str:
    return "" if not token else ("•" * 8 + token[-4:] if len(token) > 8 else "•" * len(token))

def load_wallets(path: str = "wallets.txt") -> dict[str, str]:
    result: dict[str, str] = {}
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), path), encoding="utf-8") as f:
            for line in f:
                if "|" in line:
                    addr, name = line.strip().split("|", 1)
                    result[addr.strip()] = name.strip()
    except FileNotFoundError:
        pass
    return result

WALLETS = load_wallets()

def is_owner(chat_id: Any) -> bool:
    return bool(OWNER_CHAT_ID) and str(chat_id) == OWNER_CHAT_ID

def is_allowed(chat_id: Any) -> bool:
    return is_owner(chat_id) or str(chat_id) in USERS

def recipients() -> list[int]:
    ids = [OWNER_CHAT_ID, *USERS]
    return [int(i) for i in dict.fromkeys(ids) if i.lstrip("-").isdigit()]

# ---------- Multi-Account: независимые профили владельца (DEGEN / CLASSIC) ----------
# Профиль = отдельный «пользователь» с синтетическим числовым id (>= 1e17, вне диапазона Telegram):
# свои фильтры, TP/SL, Paper-счёт, избранное, кошельки, стратегии, уведомления и статистика.
# Сообщения профиля приходят владельцу с меткой профиля. Live Trading профилям недоступен.
PROFILE_BASE = 10 ** 17
PROFILE_MODES = {"degen": "aggro", "classic": "classic"}
MAX_PROFILES = 5
PROFILES: dict[str, dict] = {}

def profiles_save() -> None:
    db.kv_set("profiles", PROFILES)

def profile_create(label: str, mode: str) -> str:
    label = label.strip()[:30]
    if not label:
        raise ValueError("Укажи название аккаунта")
    if mode not in PROFILE_MODES:
        raise ValueError("Режим: degen или classic")
    if len(PROFILES) >= MAX_PROFILES:
        raise ValueError(f"Максимум {MAX_PROFILES} аккаунтов")
    if any(p["label"].lower() == label.lower() for p in PROFILES.values()):
        raise ValueError("Аккаунт с таким названием уже есть")
    n = max([int(i) - PROFILE_BASE for i in PROFILES] + [0]) + 1
    pid = str(PROFILE_BASE + n)
    PROFILES[pid] = {"label": label, "mode": mode}
    USERS[pid] = "profile: " + label
    USER_SETTINGS[pid] = {}
    apply_preset(pid, PROFILE_MODES[mode])  # сохраняет настройки и USERS
    subscriptions.set_subscription(db.db(), pid, "elite")
    profiles_save()
    db.audit("owner", "profile_create", f"{pid} {label} {mode}")
    return pid

def profile_delete(pid: str) -> None:
    if pid not in PROFILES:
        raise ValueError("Нет такого аккаунта")
    for t in TRADES:  # открытые позиции профиля закрываем из выдачи, история сделок остаётся
        r = t.get("recipients")
        if r and pid in r and not ((t.get("u") or {}).get(pid) or {}).get("closed"):
            raise ValueError("У аккаунта есть открытые сделки: дождись закрытия")
    for d in (PROFILES, USERS, USER_SETTINGS, USER_WALLETS, USER_WATCH, PAPER_ACCTS, PRESET_OF):
        d.pop(pid, None)
    db.kv_set("presets", PRESET_OF)
    profiles_save()
    save_settings()
    paper_save()
    db.audit("owner", "profile_delete", pid)

def mint_audience(mint: str) -> list[int]:
    """Кому слать алерты по монете: тем, кто получил по ней сигнал (позиция не закрыта) или держит её в избранном.
    Остальные пользователи алерты по чужим монетам не получают."""
    ids: set[str] = set()
    tr = (tracked.get(mint) or {}).get("trade") or {}
    for u, st in (tr.get("u") or {}).items():
        if not (st or {}).get("closed"):
            ids.add(str(u))
    for u, w in all_watchlists().items():
        if mint in w:
            ids.add(str(u))
    return [int(u) for u in ids if u.lstrip("-").isdigit() and is_allowed(u)]

async def broadcast(text: str, to: list | None = None, flag: str | None = None) -> None:
    """to — только этим chat_id (None = всем); flag — личная настройка-переключатель получателя."""
    ids = recipients() if to is None else [int(i) for i in to if str(i).lstrip("-").isdigit()]
    for chat_id in ids:
        if flag and not uset(chat_id, flag):
            continue
        dest, body = chat_id, text
        prof = PROFILES.get(str(chat_id))
        if prof:  # уведомления профиля приходят владельцу с меткой
            dest, body = int(OWNER_CHAT_ID), f"<b>[{html.escape(prof['label'])}]</b>\n" + text
        try:
            await bot.send_message(dest, body, parse_mode="HTML", disable_web_page_preview=True)
        except Exception as exc:
            log.warning("Не удалось отправить %s: %s", dest, exc)

async def send_alert(kind: str, mint: str, text: str, cooldown: float = adv.ALERT_COOLDOWN, signal: str | None = None,
                     to: list | None = None) -> None:
    """Advanced Alerts: личный переключатель вида, защита от повторов, журнал. signal — признак для оценки угрозы Rug Pull."""
    now = time.time()
    if signal and mint:
        adv.add_threat(THREAT_FLAGS, mint, signal, now)
    flag = adv.ALERT_KINDS[kind][2]
    ids = (mint_audience(mint) if mint else []) if to is None else [int(i) for i in to]
    if not any(uset(i, flag) for i in ids):
        return
    if not adv.should_send(ALERT_SENT, kind, mint, now, cooldown):
        return
    adv.log_alert(kind, mint, text)
    await broadcast(text, to=ids, flag=flag)
    if signal and mint:
        await threat_check(mint, to)

async def threat_check(mint: str, to: list | None = None) -> None:
    t = adv.rug_threat(THREAT_FLAGS.get(mint), time.time())
    if t["status"] != "RISK":
        return
    if to is None:  # только тем, у кого эта монета в сигналах/избранном, а не всем пользователям
        to = mint_audience(mint)
    if not to:
        return
    tr = tracked.get(mint)
    label = f"{tr['name']} (${tr['symbol']})" if tr else mint[:8] + "…"
    if not any(uset(i, "ALERT_RUG_THREAT") for i in to) or not adv.should_send(ALERT_SENT, "RUG_THREAT", mint, time.time(), 6 * 3600):
        return
    text = (f"☠️ <b>Угроза Rug Pull: {label}</b>\nСовпало несколько признаков: " + "; ".join(t["notes"]) +
            ".\n⚠️ Это эвристика по доступным данным: она не доказывает мошенничество и не заменяет собственную проверку.\n"
            f"<code>{mint}</code>")
    adv.log_alert("RUG_THREAT", mint, text)
    await broadcast(text, to=to, flag="ALERT_RUG_THREAT")


def save_trades() -> None:
    db.save_trades(TRADES, WATCH)
    db.kv_set("user_watch", USER_WATCH)

def load_trades() -> None:
    trades, watch = db.load_trades()
    TRADES.extend(trades)
    WATCH.update(watch)
    USER_WATCH.update(db.kv_get("user_watch") or {})
    for tr in TRADES:  # открытые сделки продолжают отслеживаться после рестарта
        if tr.get("status") == "open" or any(not v.get("closed") for v in (tr.get("u") or {}).values()):
            tracked[tr["mint"]] = {
                "name": tr["name"], "symbol": tr["symbol"], "price": tr["entry"], "url": tr["url"],
                "found_at": datetime.fromisoformat(tr["found_at"]), "notified": set(tr.get("hits", [])),
                "last": tr.get("last") or tr["entry"], "max_pct": tr.get("max_pct", 0.0), "trade": tr,
                "liq": tr.get("liq", 0.0),
            }

def _usd_or(v: float, ok: bool, empty: str) -> str:
    return f"{v:+,.2f}$" if ok else empty

STATS_RESET: dict[str, str] = {}  # chat_id -> ISO-время сброса Win/Red статистики (сделки не удаляются)

def after_reset(t: dict, uid: Any) -> bool:
    r = STATS_RESET.get(str(uid))
    return not r or str(t.get("found_at", "")) >= r

def reset_stats(uid: Any) -> None:
    STATS_RESET[str(uid)] = datetime.now(timezone.utc).isoformat()
    db.kv_set("stats_reset", STATS_RESET)
    db.audit("owner" if is_owner(uid) else str(uid), "stats_reset", "")

def trade_stats(uid: Any = None) -> dict:
    uid = OWNER_CHAT_ID if uid is None else uid
    mine = [(t, *user_view(t, uid)) for t in TRADES if my_trade(t, uid) and after_reset(t, uid)]
    closed = [(t, st, ex) for t, st, ex in mine if st == "closed"]
    wins = [x for x in closed if x[2] > 0]
    curve, total = [], 0.0
    for _, _, ex in closed[-100:]:
        total += ex
        curve.append(round(total, 1))
    pnl = [ex for _, _, ex in closed]
    return {
        "signals": len(mine), "open": len(mine) - len(closed), "closed": len(closed),
        "wins": len(wins), "win_rate": round(len(wins) / len(closed) * 100, 1) if closed else 0.0,
        "total_pnl": round(sum(pnl), 1), "avg_pnl": round(sum(pnl) / len(pnl), 1) if pnl else 0.0,
        "best": round(max(pnl), 1) if pnl else 0.0, "worst": round(min(pnl), 1) if pnl else 0.0,
        "curve": curve,
    }

async def rug_report(mint: str, fresh: bool = False) -> dict:
    cached = RUG_CACHE.get(mint)
    if cached and not fresh and asyncio.get_event_loop().time() - cached[0] < 300:
        return cached[1]
    try:
        report = await get_json(RUGCHECK_REPORT_URL.format(mint))
    except Exception as exc:
        log.warning("RugCheck report error for %s: %s", mint, exc)
        return {}
    if not isinstance(report, dict):
        return {}
    RUG_CACHE[mint] = (asyncio.get_event_loop().time(), report)
    if len(RUG_CACHE) > 300:
        for key in list(RUG_CACHE)[:100]:
            RUG_CACHE.pop(key, None)
    return report

def anti_rug(report: dict, C: dict | None = None) -> tuple[bool, list[str], dict]:
    C = C or scan_cfg(OWNER_CHAT_ID)
    """Анти-раг проверка по полному отчёту RugCheck: (проходит, причины отказа, метрики)."""
    if not report:
        return (not C["RUGCHECK_REQUIRED"], ["нет отчёта RugCheck"], {})
    known = report.get("knownAccounts") or {}
    pcts, insiders_pct = [], 0.0
    for h in report.get("topHolders") or []:
        h = h or {}
        info = known.get(h.get("address")) or known.get(h.get("owner")) or {}
        if str(info.get("type", "")).upper() in {"AMM", "CEX", "PROTOCOL"}:
            continue
        pct = number(h.get("pct"))
        pcts.append(pct)
        if h.get("insider"):
            insiders_pct += pct
    pcts.sort(reverse=True)
    lp_locked = max((number(((m or {}).get("lp") or {}).get("lpLockedPct")) for m in report.get("markets") or []), default=0.0)
    bundle = number(report.get("graphInsidersDetected")) > 0 or bool(report.get("insiderNetworks"))
    metrics = {
        "top1": round(pcts[0], 1) if pcts else 0.0, "top10": round(sum(pcts[:10]), 1),
        "lp_locked": round(lp_locked, 1), "risk": int(number(report.get("score_normalised"))),
        "insiders": round(insiders_pct, 1), "bundle": bundle, "holders": int(number(report.get("totalHolders"))),
        "mint_auth": bool(report.get("mintAuthority")), "freeze_auth": bool(report.get("freezeAuthority")),
    }
    bad = []
    if report.get("rugged"):
        bad.append("токен помечен как rug")
    if C["BLOCK_AUTHORITIES"] and (metrics["mint_auth"] or metrics["freeze_auth"]):
        bad.append("есть mint/freeze authority")
    if metrics["top1"] > C["MAX_TOP1_PCT"]:
        bad.append(f"топ-1 холдер {metrics['top1']}%")
    if metrics["top10"] > C["MAX_TOP10_PCT"]:
        bad.append(f"топ-10 холдеров {metrics['top10']}%")
    if lp_locked < C["MIN_LP_LOCKED_PCT"]:
        bad.append(f"LP залочена {lp_locked:.0f}%")
    if metrics["risk"] > C["MAX_RISK_SCORE"]:
        bad.append(f"риск RugCheck {metrics['risk']}")
    if C["BLOCK_BUNDLES"] and bundle:
        bad.append("бандл / связанные кошельки")
    return (not bad, bad, metrics)

async def find_duplicate(name: str, symbol: str, mint: str, created_ms: float) -> str | None:
    """Ищет более старый и ликвидный токен с тем же тикером на Solana."""
    try:
        data = await get_json("https://api.dexscreener.com/latest/dex/search", params={"q": symbol})
    except Exception as exc:
        log.warning("Duplicate search error for %s: %s", symbol, exc)
        return None
    for pair in (data or {}).get("pairs") or []:
        base = pair.get("baseToken") or {}
        if pair.get("chainId") != "solana" or base.get("address") == mint:
            continue
        if str(base.get("symbol", "")).lower() != symbol.lower():
            continue
        if number((pair.get("liquidity") or {}).get("usd")) >= 20000 and number(pair.get("pairCreatedAt")) < created_ms:
            return f"{base.get('name', symbol)} ({base.get('address', '')[:6]}…)"
    return None

def early_score(age: float, buys: int, sells: int, liquidity: float, volume: float) -> int:
    score = 40 if age <= 30 else 25 if age <= 90 else 10 if age <= 240 else 0
    ratio = buys / max(1, sells)
    score += 25 if ratio >= 3 else 15 if ratio >= 1.8 else 5
    score += 20 if liquidity and volume / liquidity >= 0.3 else 10 if liquidity and volume / liquidity >= 0.1 else 0
    score += 15 if buys >= 40 else 8 if buys >= 20 else 0
    return min(100, score)

async def wallet_intel(mint: str, report: dict | None = None, W: dict | None = None) -> tuple[str | None, list[str]]:
    """Создатель токена и топ-холдеры из списка отслеживаемых кошельков."""
    report = report if report is not None else await rug_report(mint)
    if not report:
        return None, []
    W = WALLETS if W is None else W
    creator = W.get(str(report.get("creator") or ""))
    holders = []
    for h in report.get("topHolders") or []:
        name = W.get(str((h or {}).get("owner") or ""))
        if name and name not in holders:
            holders.append(name)
    return creator, holders

def fmt_price(x: Any) -> str:
    """Цена без научной записи: 0.00001288 вместо 1.288e-05."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "?"
    if v == 0 or v != v:
        return "0"
    a = abs(v)
    if a >= 1:
        return f"{v:,.4f}".rstrip("0").rstrip(".")
    import math
    d = min(20, max(2, -math.floor(math.log10(a)) + 3))
    return f"{v:.{d}f}".rstrip("0").rstrip(".")

def number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default

class GeckoCooldown(RuntimeError):
    """GeckoTerminal в паузе после 429: не ждём (иначе команды вроде /gem зависают), вызывающий берёт запасной путь."""

async def get_json(url: str, params: dict | None = None) -> Any:
    assert http is not None
    src = url.split("/")[2]
    is_gecko = src.lower() == "api.geckoterminal.com"
    if is_gecko and GECKO_LIMITER.cooldown_remaining() > 0:
        raise GeckoCooldown(f"GeckoTerminal cooldown {GECKO_LIMITER.cooldown_remaining():.0f}s")
    # GeckoTerminal is a shared public API. Pace every request, including retries,
    # so concurrent scan/analysis tasks cannot create a burst of requests.
    for attempt in range(3 if is_gecko else 4):
        if is_gecko:
            await GECKO_LIMITER.acquire()
        t0 = time.monotonic()
        try:
            async with http.get(url, params=params) as response:
                if response.status >= 400:
                    db.api_error(src, response.status, url[:200])
                # 4xx кроме 401/403/429 (например 404 «токен не найден») — источник ответил, это не сбой
                answered = response.status < 400 or response.status in (400, 404)
                DQ.record(src, answered, time.monotonic() - t0, response.status)
                if response.status == 429 and is_gecko:
                    wait = await GECKO_LIMITER.penalize_429(response.headers.get("Retry-After"))
                    log.warning("GeckoTerminal rate limited (429); shared cooldown %.0f seconds", wait)
                    # Не блокируем сканер ожиданием: вызывающий код сразу уйдёт на запасной источник.
                    response.raise_for_status()
                if response.status < 400 and is_gecko:
                    GECKO_LIMITER.note_ok()
                elif response.status == 429 and attempt < 3:
                    delay = min(30.0, number(response.headers.get("Retry-After"), 2.0 * (attempt + 1)))
                    await asyncio.sleep(delay)
                    continue
                response.raise_for_status()
                return await response.json()
        except aiohttp.ClientResponseError:
            raise
        except Exception:
            DQ.record(src, False, time.monotonic() - t0, None)
            raise
    raise RuntimeError(f"{src} rate limit: retry attempts exhausted")

async def get_bytes(url: str, limit: int = 1_000_000) -> bytes | None:
    """Скачивает небольшой файл (картинку токена) для сверки; None при ошибке или слишком большом размере."""
    assert http is not None
    if not url.startswith("https://"):
        return None
    async with http.get(url) as response:
        if response.status != 200 or number(response.headers.get("Content-Length")) > limit:
            return None
        data = await response.content.read(limit + 1)
        return data if len(data) <= limit else None

def narrative_score(name: str, symbol: str) -> tuple[int, list[str]]:
    text = f"{name} {symbol}".lower()
    matches = [word for word in NARRATIVE_KEYWORDS if word in text]
    return min(100, sum(NARRATIVE_KEYWORDS[word] for word in matches)), matches[:5]

def age_in_minutes(created_at: str | None) -> float:
    created = adaptive_ai.parse_ts(created_at)  # ISO (с поясом и без), секунды/миллисекунды epoch
    if created is None:
        return 10**9
    return max(0.0, (datetime.now(timezone.utc) - created).total_seconds() / 60)

def included_items(payload: dict) -> dict:
    return {
        item.get("id"): item
        for item in payload.get("included", [])
        if item.get("id")
    }

def pool_protocols(pool: dict) -> list[str]:
    """Ключи протоколов, которым может принадлежать пул, по id DEX (relationships.dex): точные правила, затем группы, иначе OTHER."""
    dex = str((((pool.get("relationships") or {}).get("dex") or {}).get("data") or {}).get("id", "")).lower()
    if not dex:
        return ["OTHER"]
    for key, _, needles in PROTO_DEFS:
        if any(n in dex for n in needles) and key not in ("PUMP", "RISERICH", "MOONSHOT", "DBC", "LAUNCHLAB", "RAYDIUM_CLMM") :
            return [key]
    for needle, keys in PROTO_GROUPS:
        if needle in dex:
            if needle == "raydium":
                return ["RAYDIUM_CPMM"] if "-cp" in dex else ["RAYDIUM_CLMM"] if "clmm" in dex else ["RAYDIUM_V4"]
            return list(keys)
    return ["OTHER"]

def extract_base_token(pool: dict, included: dict) -> tuple[str, str, str]:
    relation = pool.get("relationships", {}).get("base_token", {}).get("data") or {}
    token_id = relation.get("id", "")
    token = included.get(token_id, {}).get("attributes", {})
    mint = token_id.split("_", 1)[1] if "_" in token_id else ""
    return token.get("name", "Unknown"), token.get("symbol", "???"), mint

async def check_rug(mint: str, C: dict | None = None) -> tuple[bool, str]:
    C = C or scan_cfg(OWNER_CHAT_ID)
    try:
        report = await get_json(RUGCHECK_URL.format(mint))
    except Exception as exc:
        return (not C["RUGCHECK_REQUIRED"], f"RugCheck недоступен ({type(exc).__name__})")

    if not isinstance(report, dict):
        return False, "Нет корректного отчёта RugCheck"

    risks = report.get("risks") or []
    dangerous = []
    for risk in risks:
        if not isinstance(risk, dict):
            continue
        level = str(risk.get("level", risk.get("severity", ""))).lower()
        if level in {"danger", "critical", "high"}:
            name = str(risk.get("name") or risk.get("description") or level)
            if name.strip().lower() not in RUGCHECK_IGNORE_FLAGS:
                dangerous.append(name)

    if dangerous:
        return False, "Опасные флаги: " + ", ".join(dangerous[:3])
    return True, "Отчёт получен; ручная проверка обязательна"

async def get_dex_data(mint: str) -> dict | None:
    try:
        rows = await get_json(DEX_TOKEN_URL + mint)
        if isinstance(rows, list) and rows:
            return max(rows, key=lambda row: number((row.get("liquidity") or {}).get("usd")))
    except Exception as exc:
        log.warning("DexScreener error for %s: %s", mint, exc)
    return None

async def get_dex_pairs(mint: str) -> list[dict]:
    try:
        rows = await get_json(DEX_TOKEN_URL + mint)
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    except Exception as exc:
        log.warning("DexScreener pairs error for %s: %s", mint, exc)
        return []

async def run_analysis(mint: str, pool: str, report: dict, price: float, liquidity: float, fdv: float,
                       attrs: dict | None, holders: list[str]) -> dict:
    return await intel.analyze(get_json, rpc if SOLANA_RPC_URL else None, mint=mint, pool=pool, report=report,
                               price=price, liquidity=liquidity, fdv=fdv, attrs=attrs, known_holders=holders)

async def extend_analysis(a: dict | None, *, mint: str, name: str, symbol: str, dex: dict | None, report: dict,
                          metrics: dict | None, rug_ok: bool | None, early: float | None, narrative: float | None,
                          buys: float, sells: float, liquidity: float, volume: float, created_ms: float) -> dict:
    """Добавляет к анализу модули этапа 3: Duplicates, Data Quality, Unified Score (прежние ключи не трогает)."""
    a = dict(a or {})
    if DUP_ADVANCED:
        info = (dex or {}).get("info") or {}
        a["dup"] = await intel.safe(intel2.duplicate_check(
            get_json, get_bytes, mint=mint, name=name, symbol=symbol, image=info.get("imageUrl"),
            socials=intel2.social_keys(info), created_ms=created_ms))
    a["dq"] = intel2.token_data_quality(report, dex, a, DQ.report())
    # Расширенный explainable Anti-Rug: отсутствующие поля не считаются безопасными.
    a["anti_rug2"] = anti_rug2.analyze(report, liquidity_usd=liquidity)
    a["unified"] = intel2.unified_score(
        antirug=intel2.antirug_component(report, metrics), early=early, smart=intel2.smart_component(a.get("smart")),
        market=intel2.market_component(buys, sells, liquidity, volume), narrative=narrative, analysis=a, rug_ok=rug_ok)
    # Elite Gem Score v1: deterministic and explainable. Missing source fields remain UNKNOWN.
    changes = (dex or {}).get("priceChange") or {}
    volume_24h = ((dex or {}).get("volume") or {}).get("h24")
    risk_flags = [k for k in ("sell", "liquidity", "sniper", "dev", "volume", "dup")
                  if (a.get(k) or {}).get("status") == "RISK"]
    if (a["anti_rug2"] or {}).get("status") == "RISK":
        risk_flags.append("anti_rug2")
    a["gem_score"] = elite.gem_score(
        liquidity_usd=liquidity, volume_24h_usd=volume_24h,
        holders=(metrics or {}).get("holders"), top10_pct=(metrics or {}).get("top10"),
        top1_pct=(metrics or {}).get("top1"),
        dev_launches=intel2.dev_launch_count(str((report or {}).get("creator") or "")) if (report or {}).get("creator") else None,
        dev_known=bool((report or {}).get("creator")),
        price_change_1h_pct=changes.get("h1"), price_change_24h_pct=changes.get("h24"),
        buys=buys, sells=sells,
        anti_rug_status="RISK" if rug_ok is False or a["anti_rug2"].get("status") == "RISK" else "CLEAR" if rug_ok is True and a["anti_rug2"].get("status") == "CLEAR" else "UNKNOWN",
        rugged=bool((report or {}).get("rugged")), risk_flags=risk_flags)
    return a

def record_scan_rejection(mint: str, name: str, symbol: str, reason: str, *, price: float = 0.0,
                          liquidity: float = 0.0, age: float = 0.0, fdv: float = 0.0, mode: str = "unknown") -> None:
    """Сохраняет отклонённого кандидата без изменения решения фильтра."""
    if not mint:
        return
    ts = datetime.now(timezone.utc).isoformat()
    price = price if price > 0 else None
    try:
        with db._lock:
            db.db().execute(
                "INSERT INTO scan_rejections(mint,name,symbol,reason,first_seen,last_seen,reject_price,current_price,peak_price,liquidity,age_minutes,fdv_usd,rejection_count) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1) "
                "ON CONFLICT(mint) DO UPDATE SET name=excluded.name,symbol=excluded.symbol,reason=excluded.reason,last_seen=excluded.last_seen, "
                "current_price=COALESCE(excluded.reject_price,scan_rejections.current_price), "
                "peak_price=MAX(COALESCE(scan_rejections.peak_price,0),COALESCE(excluded.reject_price,0)), "
                "liquidity=excluded.liquidity,age_minutes=excluded.age_minutes,fdv_usd=excluded.fdv_usd, "
                "rejection_count=scan_rejections.rejection_count+1",
                (mint, name[:100], symbol[:40], reason, ts, ts, price, price, price,
                 max(0.0, liquidity), max(0.0, age), max(0.0, fdv)),
            )
            db.db().execute("DELETE FROM scan_rejections WHERE last_seen < ?", ((datetime.now(timezone.utc)-timedelta(days=30)).isoformat(),))
            db.db().execute("DELETE FROM scan_diagnostics WHERE ts < ?", ((datetime.now(timezone.utc)-timedelta(days=30)).isoformat(),))
            adaptive_ai.record_event(db.db(), "REJECTED", mint, mode, reason, age=age if age < 10**8 else None,
                                     price=price, liquidity=max(0.0, liquidity))
    except Exception:
        log.exception("record_scan_rejection failed for %s", mint)


async def refresh_rejected_candidates(limit: int = 20) -> None:
    """Обновляет цены последних отклонённых кандидатов с ограничением запросов."""
    try:
        rows = db.db().execute(
            "SELECT mint FROM scan_rejections ORDER BY last_seen DESC LIMIT ?", (max(1, min(limit, 40)),)
        ).fetchall()
        for row in rows:
            mint = str(row[0])
            dex = await get_dex_data(mint)
            price = number((dex or {}).get("priceUsd"))
            if price <= 0:
                continue
            liq = number(((dex or {}).get("liquidity") or {}).get("usd"))
            with db._lock:
                db.db().execute(
                    "UPDATE scan_rejections SET reject_price=COALESCE(reject_price,?),current_price=?,peak_price=MAX(COALESCE(peak_price,0),?),liquidity=CASE WHEN ?>0 THEN ? ELSE liquidity END WHERE mint=?",
                    (price, price, price, liq, liq, mint),
                )
    except Exception:
        log.exception("refresh_rejected_candidates")


def feed_upsert(pool: dict, included: dict) -> str:
    """Записывает метрики каждого увиденного пула в scan_feed (источник данных для вкладки Scanner)."""
    name, symbol, mint = extract_base_token(pool, included)
    if not mint:
        return ""
    a = pool.get("attributes", {})
    tx5 = (a.get("transactions") or {}).get("m5") or {}
    ts = datetime.now(timezone.utc).isoformat()
    price = number(a.get("base_token_price_usd"))
    url = "https://dexscreener.com/solana/" + str(a.get("address") or mint)
    try:
        with db._lock:
            if not db.db().execute("SELECT 1 FROM scan_feed WHERE mint=?", (mint,)).fetchone():
                adaptive_ai.record_event(db.db(), "FOUND", mint, "all", "FOUND", liquidity=number(a.get("reserve_in_usd")))
            db.db().execute(
                "INSERT INTO scan_feed(mint,name,symbol,url,first_seen,last_seen,age_minutes,liquidity,fdv_usd,volume_5m,buys_5m,sells_5m,price,protocols,verdict) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'NEW') "
                "ON CONFLICT(mint) DO UPDATE SET name=excluded.name,symbol=excluded.symbol,url=excluded.url,last_seen=excluded.last_seen,"
                "age_minutes=excluded.age_minutes,liquidity=excluded.liquidity,fdv_usd=excluded.fdv_usd,volume_5m=excluded.volume_5m,"
                "buys_5m=excluded.buys_5m,sells_5m=excluded.sells_5m,price=excluded.price,protocols=excluded.protocols,"
                "verdict=CASE WHEN scan_feed.verdict='SIGNAL' THEN 'SIGNAL' ELSE 'NEW' END",
                (mint, name[:100], symbol[:40], url, ts, ts, age_in_minutes(a.get("pool_created_at")),
                 number(a.get("reserve_in_usd")), number(a.get("fdv_usd")), number((a.get("volume_usd") or {}).get("m5")),
                 int(number(tx5.get("buys"))), int(number(tx5.get("sells"))), price, ",".join(pool_protocols(pool))))
            db.db().execute("DELETE FROM scan_feed WHERE last_seen < ?", ((datetime.now(timezone.utc) - timedelta(days=3)).isoformat(),))
    except Exception:
        log.exception("feed_upsert failed for %s", mint)
    return mint

def feed_verdict(mint: str, verdict: str, reason: str = "") -> None:
    if not mint:
        return
    try:
        with db._lock:
            db.db().execute("UPDATE scan_feed SET verdict=?, reason=? WHERE mint=? AND verdict<>'SIGNAL'", (verdict, reason, mint))
    except Exception:
        log.exception("feed_verdict failed for %s", mint)

def is_blacklisted(mint: str) -> bool:
    return bool(mint) and mint in (db.kv_get("blacklist") or {})

AGE_RETRY: dict[str, int] = {}
AGE_NEXT_TRY: dict[str, float] = {}
AGE_RETRY_MAX = 3
AGE_RETRY_DELAYS = (60, 120, 240)  # сек. между повторными проверками токена с неизвестным AGE

def _scan_event(kind: str, mint: str, mode: str = "all", reason: str = "") -> None:
    try:
        with db._lock:
            adaptive_ai.record_event(db.db(), kind, mint, mode, reason)
    except Exception:
        log.exception("scan event %s failed", kind)

async def inspect_pool(pool: dict, included: dict, C: dict | None = None) -> dict | None:
    mint = feed_upsert(pool, included)
    if is_blacklisted(mint):
        if pool.get("id"):
            seen_pool_ids.add(pool["id"])
        feed_verdict(mint, "REJECTED", "BLACKLIST")
        return None
    mode = (C or {}).get("_MODE") or scan_cfg(OWNER_CHAT_ID)["_MODE"]
    if mint and AGE_NEXT_TRY.get(mint, 0) <= time.time():
        _scan_event("CHECKED", mint, mode)
    res = await _inspect_pool(pool, included, C)
    if res:
        _scan_event("PASSED", mint, mode)
        with db._lock:
            db.db().execute("UPDATE scan_feed SET verdict='SIGNAL', reason='' WHERE mint=?", (mint,))
    else:
        with db._lock:
            db.db().execute("UPDATE scan_feed SET verdict='REJECTED', reason='SAFETY' WHERE mint=? AND verdict='NEW'", (mint,))
    return res


async def _inspect_pool(pool: dict, included: dict, C: dict | None = None) -> dict | None:
    C = C or scan_cfg(OWNER_CHAT_ID)
    name, symbol, mint = extract_base_token(pool, included)
    if not mint:
        return None

    if AGE_NEXT_TRY.get(mint, 0) > time.time():
        return None  # ждём следующую повторную проверку AGE_UNKNOWN
    attrs = pool.get("attributes", {})
    age_reason, age_value = adaptive_ai.classify_pool_age(attrs.get("pool_created_at"), C["MIN_AGE_MINUTES"], C["MAX_AGE_HOURS"] * 60)
    age = age_value if age_value is not None else 0.0
    liquidity = number(attrs.get("reserve_in_usd"))
    volume = attrs.get("volume_usd") or {}
    volume_5m = number(volume.get("m5"))
    transactions = attrs.get("transactions") or {}
    tx5 = transactions.get("m5") or {}
    buys = int(number(tx5.get("buys")))
    sells = int(number(tx5.get("sells")))
    fdv_usd = number(attrs.get("fdv_usd"))
    initial_price = number(attrs.get("base_token_price_usd"))
    mode = C.get("_MODE") or "unknown"
    def reject(reason: str, price: float = 0.0) -> None:
        if reason == "AGE_UNKNOWN" and AGE_RETRY.get(mint, 0) < AGE_RETRY_MAX:
            # Нет даты создания пары: не отказ, а повторная проверка позже (данные источника могут появиться).
            n = AGE_RETRY.get(mint, 0)
            AGE_RETRY[mint] = n + 1
            AGE_NEXT_TRY[mint] = time.time() + AGE_RETRY_DELAYS[min(n, len(AGE_RETRY_DELAYS) - 1)]
            _scan_event("RETRY", mint, mode, "AGE_UNKNOWN")
            if len(AGE_RETRY) > 5000:
                for k in list(AGE_RETRY)[:1000]:
                    AGE_RETRY.pop(k, None); AGE_NEXT_TRY.pop(k, None)
            feed_verdict(mint, "NEW", "AGE_RETRY")
            return
        if pool.get("id"):
            seen_pool_ids.add(pool["id"])
        record_scan_rejection(mint, name, symbol, reason, price=price or initial_price,
                              liquidity=liquidity, age=age, fdv=fdv_usd, mode=mode)
        feed_verdict(mint, "REJECTED", reason)

    if age_reason != "OK":
        reject(age_reason)
        return None
    if not any(C.get("PROTO_" + k, True) for k in pool_protocols(pool)):
        reject("PROTOCOL")
        return None
    if liquidity < C["MIN_LIQUIDITY_USD"] or volume_5m < C["MIN_VOLUME_5M_USD"]:
        reject("LIQUIDITY_OR_VOLUME")
        return None
    if buys + sells < C["MIN_TXNS_5M"] or sells > buys * 1.5 or buys < C["MIN_BUYERS_5M"]:
        reject("ACTIVITY")
        return None
    if fdv_usd and not C["MIN_MCAP_USD"] <= fdv_usd <= C["MAX_MCAP_USD"]:
        reject("FDV")
        return None

    if pool.get("id"):
        seen_pool_ids.add(pool["id"])  # дошёл до платных проверок: решение принято, повторно не разбираем
    safe, risk_message = await check_rug(mint, C)
    if not safe:
        log.info("Rejected %s: %s", symbol, risk_message)
        reject("RUGCHECK", initial_price)
        return None

    report = await rug_report(mint)
    ok, bad, metrics = anti_rug(report, C)
    if not ok:
        log.info("Anti-rug rejected %s: %s", symbol, ", ".join(bad))
        reject("ANTI_RUG", initial_price)
        return None

    created_ms = (datetime.now(timezone.utc).timestamp() - age * 60) * 1000
    duplicate = await find_duplicate(name, symbol, mint, created_ms)
    if duplicate and C["BLOCK_DUPLICATES"]:
        log.info("Duplicate rejected %s: copy of %s", symbol, duplicate)
        return None

    early = early_score(age, buys, sells, liquidity, volume_5m)
    if early < C["MIN_EARLY_SCORE"]:
        reject("EARLY_SCORE", initial_price)
        return None

    dex = await get_dex_data(mint)
    if dex:
        liquidity = max(liquidity, number((dex.get("liquidity") or {}).get("usd")))

    score, themes = narrative_score(name, symbol)
    words = {w for w in re.split(r"[^a-z0-9]+", f"{name} {symbol}".lower()) if len(w) >= 3}
    trend = sorted(words & set(MARKET["words"]))
    if trend:
        score = min(100, score + 15)
        themes = (themes + [f"тренд:{w}" for w in trend])[:6]
    dev_name, smart_holders = await wallet_intel(mint, report, C["_W"])
    # Известный дев или 2+ отслеживаемых кошелька среди холдеров заменяют нарратив-фильтр
    trusted = bool(dev_name) or len(smart_holders) >= 2
    if score < C["MIN_NARRATIVE_SCORE"] and not trusted:
        reject("NARRATIVE", initial_price)
        return None

    pool_address = attrs.get("address", "")
    price_now = number((dex or {}).get("priceUsd")) or number(attrs.get("base_token_price_usd"))
    analysis = None
    if INTEL_ENABLED:
        analysis = await run_analysis(mint, pool_address, report, price_now, liquidity, fdv_usd, attrs, smart_holders)
    try:
        analysis = await extend_analysis(analysis, mint=mint, name=name, symbol=symbol, dex=dex, report=report, metrics=metrics,
                                         rug_ok=ok, early=early, narrative=score, buys=buys, sells=sells,
                                         liquidity=liquidity, volume=volume_5m, created_ms=created_ms)
    except Exception:
        log.exception("extend_analysis")
    if C["MIN_UNIFIED_SCORE"] and not (analysis and "unified" in analysis):
        reject("UNIFIED_UNKNOWN", price_now)
        return None  # оценка не посчитана: UNKNOWN не проходит активный фильтр
    if analysis and "unified" in analysis:
        u = analysis["unified"]
        if C["MIN_UNIFIED_SCORE"] and (u["data"].get("score") is None or u["data"]["score"] < C["MIN_UNIFIED_SCORE"]):
            log.info("Unified Score rejected %s: %s", symbol, u["data"].get("score"))
            reject("UNIFIED_SCORE", price_now)
            return None
        if C["BLOCK_DUP_STRONG"] and (analysis.get("dup") or {}).get("status") == "RISK":
            log.info("Advanced duplicate rejected %s", symbol)
            reject("DUPLICATE_STRONG", price_now)
            return None
    if analysis:
        if C["BLOCK_SELL_RISK"] and analysis.get("sell", {}).get("status") == "RISK":
            log.info("Sellability rejected %s: %s", symbol, "; ".join(analysis["sell"]["notes"]))
            reject("SELLABILITY", price_now)
            return None
        if C["BLOCK_WASH"] and analysis.get("volume", {}).get("status") == "RISK":
            log.info("Wash trading rejected %s", symbol)
            reject("WASH_TRADING", price_now)
            return None
    return {
        "analysis": analysis,
        "name": name,
        "symbol": symbol,
        "mint": mint,
        "pool": pool_address,
        "age": age,
        "liquidity": liquidity,
        "volume": volume_5m,
        "buys": buys,
        "sells": sells,
        "fdv": number(attrs.get("fdv_usd")),
        "score": score,
        "themes": themes,
        "risk": risk_message,
        "dev": dev_name,
        "smart": smart_holders,
        "metrics": metrics,
        "early": early,
        "duplicate": duplicate,
        "creator": str(report.get("creator") or ""),
        "creator_balance": number(report.get("creatorBalance")),
        "wallets_in": {n: h_pct for n, h_pct in holder_pcts(report, C["_W"]).items()},
        "price": number((dex or {}).get("priceUsd")) or number(attrs.get("base_token_price_usd")),
        "dex_url": (dex or {}).get("url"),
        "url": (dex or {}).get("url") or f"https://www.geckoterminal.com/solana/pools/{pool_address}",
    }

def holder_pcts(report: dict, W: dict | None = None) -> dict[str, float]:
    """Доля каждого отслеживаемого кошелька среди топ-холдеров."""
    W = WALLETS if W is None else W
    result: dict[str, float] = {}
    for h in report.get("topHolders") or []:
        name = W.get(str((h or {}).get("owner") or ""))
        if name:
            result[name] = number(h.get("pct"))
    return result

def user_tp(uid: Any = None) -> tuple[float, float, float]:
    uid = OWNER_CHAT_ID if uid is None else uid
    return uset(uid, "TP1_PCT"), uset(uid, "TP2_PCT"), uset(uid, "TP3_PCT")

def levels(price: float, uid: Any = None) -> dict:
    uid = OWNER_CHAT_ID if uid is None else uid
    return {
        "tp": [price * (1 + x / 100) for x in user_tp(uid)],
        "sl": price * (1 - uset(uid, "SL_PCT") / 100),
    }

def reasons(item: dict) -> list[str]:
    m = item.get("metrics") or {}
    out = [f"ликвидность ${item['liquidity']:,.0f}, объём 5м ${item['volume']:,.0f}",
           f"давление покупателей {item['buys']}/{item['sells']}"]
    if item["themes"]:
        out.append("нарратив: " + ", ".join(item["themes"]))
    if item.get("dev"):
        out.append(f"известный дев {item['dev']}")
    if item.get("smart"):
        out.append("смарт-кошельки: " + ", ".join(item["smart"][:4]))
    if m.get("lp_locked", 0) >= 50:
        out.append(f"LP залочена на {m['lp_locked']:.0f}%")
    if item.get("early", 0) >= 60:
        out.append(f"ранний вход (Early {item['early']})")
    return out

def make_signal(item: dict, uid: Any = None) -> str:
    uid = OWNER_CHAT_ID if uid is None else uid
    lv = levels(item["price"], uid)
    m = item.get("metrics") or {}
    price = item["price"]
    tps = " | ".join(f"TP{i + 1} ${fmt_price(p)} (+{pc:g}%)" for i, (p, pc) in enumerate(zip(lv["tp"], user_tp(uid))))
    guard = ""
    if m:
        guard = (f"🛡 Anti-Rug: риск {m['risk']}/100, топ-1 {m['top1']}%, топ-10 {m['top10']}%, "
                 f"LP lock {m['lp_locked']:.0f}%, холдеров {m['holders']}\n"
                 f"Authority: {'есть' if m['mint_auth'] or m['freeze_auth'] else 'отозваны'}, "
                 f"бандлы: {'найдены' if m['bundle'] else 'нет'}"
                 + (f", копия: {item['duplicate']}" if item.get("duplicate") else "") + "\n")
    return (
        "🟢 <b>SOLANA GEM HUNTER</b>"
        + (" 🌱 <b>EARLY GEM</b>" if item.get("early", 0) >= 60 else "") + "\n\n"
        f"<b>{item['name']} (${item['symbol']})</b>\n"
        f"Вход: ${fmt_price(price)}\n"
        f"{tps}\n"
        f"Stop Loss: ${fmt_price(lv['sl'])} (-{uset(uid, 'SL_PCT'):g}%)\n"
        f"💡 Почему: {'; '.join(reasons(item))}\n\n"
        f"Возраст пары: {item['age']:.0f} мин.\n"
        f"Ликвидность: ${item['liquidity']:,.0f}\n"
        f"Объём за 5 мин: ${item['volume']:,.0f}\n"
        f"FDV: ${item['fdv']:,.0f}\n"
        f"Нарратив-score: {item['score']}/100\n"
        + guard
        + (f"👤 <b>Известный дев:</b> {item['dev']}\n" if item.get("dev") else "")
        + (f"🧠 <b>Отслеживаемые кошельки в топ-холдерах:</b> {', '.join(item['smart'][:8])}\n" if item.get("smart") else "")
        + (("\n🔬 <b>Анализ</b> (UNKNOWN = данных недостаточно, это не «безопасно»)\n"
            + intel.format_analysis(item.get("analysis")) + "\n") if item.get("analysis") else "")
        + "\n"
        "⚠️ Это предварительный фильтр, не гарантия безопасности или прибыли.\n\n"
        f'<a href="{item["url"]}">Открыть пару</a> | '
        f'<a href="https://axiom.trade/meme/{item["pool"]}">Axiom</a>\n'
        f"💬 <i>{html.escape(quotes.quote(0.0))}</i>\n"
        f"🔗 <a href=\"https://dexscreener.com/solana/{item['mint']}\">DexScreener</a> | "
        f"<a href=\"https://solscan.io/token/{item['mint']}\">Solscan</a> | "
        f"<a href=\"https://rugcheck.xyz/tokens/{item['mint']}\">RugCheck</a>\n"
        f"<code>{item['mint']}</code>"
    )

def fmt_pct(p: float) -> str:
    return f"{p:+.1f}%"

async def current_price(mint: str) -> float:
    dex = await get_dex_data(mint)
    return number((dex or {}).get("priceUsd"))

# ---------- Paper Trading 2.0 ----------
PAPER_ACCT: dict = {}  # счёт владельца
PAPER_ACCTS: dict[str, dict] = {}  # счета остальных пользователей
PAPER_OUT: list[tuple[str, str]] = []
PNL_CARD_OUT: list[tuple[str, bytes, str]] = []

def acct_of(uid: Any) -> dict:
    if is_owner(uid):
        return PAPER_ACCT
    return PAPER_ACCTS.setdefault(str(uid), paper.new_account(PAPER_START_USD))

def paper_load() -> None:
    global PAPER_ACCT
    PAPER_ACCT = db.kv_get("paper_account") or paper.new_account(PAPER_START_USD)
    PAPER_ACCTS.update(db.kv_get("paper_accounts") or {})

def paper_save() -> None:
    db.kv_set("paper_account", PAPER_ACCT)
    db.kv_set("paper_accounts", PAPER_ACCTS)

def paper_cost(uid: Any) -> dict:
    return {"fee_pct": uset(uid, "PAPER_FEE_PCT"), "slip_pct": uset(uid, "PAPER_SLIPPAGE_PCT")}

def paper_pos(trade: dict, uid: Any) -> dict | None:
    p = trade.get("paper") if is_owner(uid) else (trade.get("paper_u") or {}).get(str(uid))
    return p if isinstance(p, dict) else None

def paper_open(trade: dict, price: float, liquidity: float, uid: Any = None) -> None:
    uid = OWNER_CHAT_ID if uid is None else uid
    _acct = acct_of(uid)
    _ok, _why = risk.entry_gate(
        positions=[{**p, "mint": t.get("mint", "")} for t in TRADES for p in [paper_pos(t, uid)] if p],
        equity=paper_equity(uid), start_equity=_acct.get("start", 0.0),
        mint=trade.get("mint", ""), size_usd=uset(uid, "PAPER_POSITION_USD"),
        max_positions=uset(uid, "RISK_MAX_POSITIONS"), max_exposure_pct=uset(uid, "RISK_MAX_EXPOSURE_PCT"),
        daily_loss_pct=uset(uid, "RISK_DAILY_LOSS_PCT"), kill_switch=bool(uset(uid, "RISK_KILL_SWITCH")),
        max_position_pct=uset(uid, "RISK_MAX_POSITION_PCT"), max_trade_risk_pct=uset(uid, "RISK_MAX_TRADE_RISK_PCT"),
        stop_loss_pct=uset(uid, "SL_PCT"))
    if _ok and uset(uid, "RISK_MAX_CORRELATED"):
        _open = [t.get("mint", "") for t in TRADES for p in [paper_pos(t, uid)] if p and p.get("status") == "open"]
        with db._lock:
            _rows = [dict(r) for r in db.db().execute("SELECT mint, wallet, buys FROM pool_flow_wallets WHERE buys>0")]
        _ok, _why = risk.correlation_gate(uset(uid, "RISK_MAX_CORRELATED"), trade.get("mint", ""), _open, _rows)
    if not _ok:
        log.info("Paper: вход %s заблокирован риск-менеджером: %s", trade.get("symbol"), _why)
        return
    pos = paper.open_position(_acct, price, uset(uid, "PAPER_POSITION_USD"), liquidity, **paper_cost(uid))
    if not pos:
        log.info("Paper: позиция по %s не открыта (нет цены или недостаточно виртуального баланса)", trade.get("symbol"))
        return
    if is_owner(uid):
        trade["paper"] = pos
    else:
        trade.setdefault("paper_u", {})[str(uid)] = pos
    fill = pos["fills"][0]
    PAPER_OUT.append((str(uid), f"📄 <b>Paper: куплено ${trade['symbol']}</b> на ${pos['size']:,.2f} "
                     f"(проскальзывание {fill['impact']:.1f}%, комиссия ${fill['fee']:.2f}); цена исполнения ${fmt_price(pos['entry_eff'])}"))

def paper_tp(t: dict, step: float, price: float, uid: Any = None) -> None:
    uid = OWNER_CHAT_ID if uid is None else uid
    pos = paper_pos(t["trade"], uid)
    if not pos or pos["status"] != "open":
        return
    tp1, tp2, _ = user_tp(uid)
    for idx, tp, share in ((1, tp1, uset(uid, "PAPER_TP1_SELL_PCT")), (2, tp2, uset(uid, "PAPER_TP2_SELL_PCT"))):
        if step == tp:
            net = paper.partial_tp(acct_of(uid), pos, idx, price, t.get("liq", 0.0), share, **paper_cost(uid))
            if net is not None:
                PAPER_OUT.append((str(uid), f"📄 <b>Paper: частичная фиксация ${t['symbol']} на TP{idx}</b>: продано {share:g}% позиции, "
                                 f"выручка ${net:,.2f}; остаток держится дальше"))
            return

def paper_close(t: dict, reason: str, uid: Any = None) -> None:
    uid = OWNER_CHAT_ID if uid is None else uid
    pos = paper_pos(t["trade"], uid)
    if not pos or pos["status"] != "open":
        return
    price = t.get("last") or t["trade"].get("last") or 0.0
    pnl = paper.close_position(acct_of(uid), pos, price, t.get("liq", 0.0), reason, **paper_cost(uid))
    if pnl is not None:
        PAPER_OUT.append((str(uid), f"📄 <b>Paper: закрыта ${t['symbol']}</b> ({reason}): PnL {pnl:+,.2f}$ ({pos['pnl_pct']:+.1f}%) "
                         f"после комиссий ${pos['fees']:.2f} и проскальзывания"))
        if pnl_user_settings(uid).get("auto_send"):
            try:
                import pnl_card
                cfg = pnl_user_settings(uid)
                fills = pos.get("fills") or []
                entry_fill = next((f for f in fills if f.get("kind") == "BUY"), {})
                exit_fill = next((f for f in reversed(fills) if f.get("kind") != "BUY"), {})
                card = pnl_card.render_trade_card(
                    t.get("name") or "", t.get("symbol") or "TOKEN",
                    number(pos.get("pnl_pct")), number(pos.get("pnl_usd")),
                    number(pos.get("size")), number(entry_fill.get("eff") or pos.get("entry_eff")),
                    number(exit_fill.get("eff") or price), _age_text(pos.get("opened")),
                    str(pos.get("trade_id") or "UNKNOWN"), cfg.get("edition", "Classic"),
                    str(t.get("mint") or ""), fills)
                PNL_CARD_OUT.append((str(uid), card, str(t.get("symbol") or "TOKEN")))
            except Exception as exc:
                log.warning("Не удалось подготовить PNL-карточку после Paper close: %s", exc)

def paper_positions(uid: Any = None) -> list[dict]:
    uid = OWNER_CHAT_ID if uid is None else uid
    return [p for p in (paper_pos(t, uid) for t in TRADES) if p]

def paper_equity(uid: Any = None) -> float:
    uid = OWNER_CHAT_ID if uid is None else uid
    open_ = [(p, t.get("last") or t.get("entry") or 0.0) for t in TRADES
             for p in [paper_pos(t, uid)] if p and p["status"] == "open"]
    return paper.equity(acct_of(uid), open_)

def paper_stats(uid: Any = None) -> dict:
    uid = OWNER_CHAT_ID if uid is None else uid
    return paper.stats(acct_of(uid), paper_positions(uid), paper_equity(uid))

async def paper_flush() -> bool:
    """Отправляет накопленные paper-сообщения, обновляет просадку и сохраняет счета. True, если были события."""
    if not PAPER_ACCT:
        return False
    paper.mark(PAPER_ACCT, paper_equity(OWNER_CHAT_ID))
    for uid, acct in PAPER_ACCTS.items():
        paper.mark(acct, paper_equity(uid))
    paper_save()
    msgs, PAPER_OUT[:] = list(PAPER_OUT), []
    for uid, m in msgs:
        await broadcast(m + "\n<i>Симуляция, не гарантия результата.</i>", to=[uid])
    cards, PNL_CARD_OUT[:] = list(PNL_CARD_OUT), []
    if bot:
        for uid, image, symbol in cards:
            try:
                await bot.send_photo(int(uid), BufferedInputFile(image, filename=f"pnl-{symbol}.jpg"))
            except Exception as exc:
                log.warning("Не удалось отправить PNL-карточку пользователю %s: %s", uid, exc)
    return bool(msgs or cards)

# ---------- Live Trading (реальные свопы через Jupiter) ----------
LIVE_DEFAULTS = {"enabled": False, "buy_sol": 0.05, "slippage_pct": 15.0, "priority_sol": 0.0005,
                 "max_open": 3, "daily_limit_sol": 0.3, "day": "", "spent": 0.0,
                 "tp1_pct": 50.0, "tp2_pct": 100.0, "tp3_pct": 200.0, "sl_pct": 30.0,
                 "max_impact_pct": 10.0}
LIVE: dict = dict(LIVE_DEFAULTS)
# Elite 2.0 starts in Paper Trading; Live swaps require an explicit deployment-level opt-in.
LIVE_TRADING_ALLOWED = os.getenv("LIVE_TRADING_ALLOWED", "false").strip().lower() in ("1", "true", "yes", "on")
LIVE_LIMITS = {"buy_sol": (0.001, 10.0), "slippage_pct": (1.0, 50.0), "priority_sol": (0.0, 0.01),
               "max_open": (1, 20), "daily_limit_sol": (0.001, 100.0),
               "tp1_pct": (1.0, 100000.0), "tp2_pct": (1.0, 100000.0), "tp3_pct": (1.0, 100000.0), "sl_pct": (1.0, 99.0),
               "max_impact_pct": (0.1, 100.0)}
_live_tasks: set = set()
_live_buy_lock = asyncio.Lock()
_live_buy_reservations: dict[str, float] = {}
_live_tp_tasks: set[tuple[str, int]] = set()

def live_load() -> None:
    LIVE.update(LIVE_DEFAULTS)
    LIVE.update({k: v for k, v in (db.kv_get("live_cfg") or {}).items() if k in LIVE_DEFAULTS})
    try:
        encrypted_key = db.kv_get("solana_key") or ""
        panel_key = secrets_store.decrypt_secret(encrypted_key) if encrypted_key else ""
        trader.load_keypair(panel_key)
    except RuntimeError as exc:
        log.error("Panel wallet key is unavailable: %s", exc)
        trader.load_keypair("")
    if not trader.configured() or not LIVE_TRADING_ALLOWED:
        LIVE["enabled"] = False

def live_save() -> None:
    db.kv_set("live_cfg", dict(LIVE))

def live_active() -> bool:
    return LIVE_TRADING_ALLOWED and bool(LIVE["enabled"]) and trader.configured() and bool(SOLANA_RPC_URL)

def live_open_count() -> int:
    # Unknown confirmation is counted as occupied until the operator reconciles it on-chain.
    return sum(1 for t in TRADES if isinstance(t.get("live"), dict)
               and t["live"].get("status") in ("open", "pending_confirmation"))

def live_spawn(coro) -> None:
    task = asyncio.create_task(coro)
    _live_tasks.add(task)
    task.add_done_callback(_live_tasks.discard)

def _live_bps() -> int:
    return int(LIVE["slippage_pct"] * 100)

def _live_prio() -> int:
    return int(LIVE["priority_sol"] * 1e9)

async def live_rug_guard(mint: str) -> str:
    """Возвращает причину отказа или пустую строку. Нет данных = отказ (fail-closed)."""
    try:
        report = await rug_report(mint, fresh=True)
    except Exception:
        report = None
    if not report:
        return "нет свежего отчёта RugCheck, ликвидность не проверена"
    if report.get("rugged"):
        return "токен помечен как rug"
    ar = anti_rug2.analyze(report)
    if ar.get("status") == "RISK":
        return "Anti-Rug: высокий риск (" + "; ".join((ar.get("notes") or [])[:2]) + ")"
    locked = [number(((m or {}).get("lp") or {}).get("lpLockedPct")) for m in report.get("markets") or []]
    if not locked:
        return "нет данных о блокировке LP, ликвидность может быть выведена"
    if max(locked) < LIVE_MIN_LP_LOCKED_PCT:
        return f"LP залочена/сожжена только на {max(locked):.0f}% (нужно ≥ {LIVE_MIN_LP_LOCKED_PCT:g}%): ликвидность можно вывести"
    return ""

def live_owner() -> list:
    return [OWNER_CHAT_ID] if OWNER_CHAT_ID else []

async def live_buy(trade: dict) -> None:
    """Реальная покупка с атомарным резервированием дневного и позиционного лимитов."""
    sym, mint = trade["symbol"], trade["mint"]
    reserved = False
    reject = ""
    try:
        async with _live_buy_lock:
            if not live_active():
                return
            if bool(uset(OWNER_CHAT_ID, "RISK_KILL_SWITCH")):
                await broadcast(f"🛑 <b>Live: ${sym} пропущен</b> — аварийная остановка включена", to=live_owner())
                return
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            if LIVE["day"] != today:
                LIVE["day"], LIVE["spent"] = today, 0.0
                _live_buy_reservations.clear()
            if mint in _live_buy_reservations or (isinstance(trade.get("live"), dict)
                    and trade["live"].get("status") in ("open", "pending_confirmation")):
                return
            buy_sol = float(LIVE["buy_sol"])
            slippage_bps, priority_lamports = _live_bps(), _live_prio()
            reserved_sol = sum(_live_buy_reservations.values())
            open_and_pending = live_open_count() + len(_live_buy_reservations)
            if open_and_pending >= int(LIVE["max_open"]):
                reject = f"⏭ <b>Live: ${sym} пропущен</b> — лимит открытых позиций {LIVE['max_open']} уже занят"
            elif LIVE["spent"] + reserved_sol + buy_sol > LIVE["daily_limit_sol"]:
                reject = f"⏭ <b>Live: ${sym} пропущен</b> — дневной лимит {LIVE['daily_limit_sol']:g} SOL исчерпан/зарезервирован"
            else:
                # Reserve before any network await, preventing concurrent signals overspending limits.
                _live_buy_reservations[mint] = buy_sol
                reserved = True
        if reject:
            await broadcast(reject, to=live_owner())
            return
        # Rug-guard: на реальные деньги покупаем только при подтверждённой защите ликвидности
        guard = await live_rug_guard(mint)
        if guard:
            await broadcast(f"🛡 <b>Live: ${sym} пропущен</b> — {guard}\n<code>{mint}</code>", to=live_owner())
            return
        sc = await trader.sellability(http, mint, buy_sol, slippage_bps, float(LIVE.get("max_impact_pct", 10.0)))
        if not sc["ok"]:  # fail-closed: RISK и UNKNOWN блокируют автопокупку
            db.audit("bot", "live_blocked_sellability", f"{mint} {sc['status']}")
            await broadcast(f"🚫 <b>Live: ${sym} пропущен</b> — Sellability {sc['status']}: {'; '.join(sc['notes'])[:300]}\n<code>{mint}</code>", to=live_owner())
            return
        bal = await trader.sol_balance(rpc)
        if bal < buy_sol + trader.FEE_RESERVE_SOL:
            await broadcast(f"⏭ <b>Live: ${sym} пропущен</b> — на кошельке {bal:.4f} SOL, нужно {buy_sol + trader.FEE_RESERVE_SOL:.4f}", to=live_owner())
            return
        _ok, _why = risk.live_daily_loss_gate([t["live"] for t in TRADES if isinstance(t.get("live"), dict)], bal,
                                              float(uset(OWNER_CHAT_ID, "RISK_DAILY_LOSS_PCT") or 0))
        if not _ok:
            await broadcast(f"🛑 <b>Live: ${sym} пропущен</b> — {_why}", to=live_owner())
            return
        _ok, _why = risk.live_exposure_gate([t["live"] for t in TRADES if isinstance(t.get("live"), dict)], bal, buy_sol,
                                            float(uset(OWNER_CHAT_ID, "RISK_MAX_EXPOSURE_PCT") or 0),
                                            float(uset(OWNER_CHAT_ID, "RISK_MAX_POSITION_PCT") or 0),
                                            float(uset(OWNER_CHAT_ID, "RISK_MAX_TRADE_RISK_PCT") or 0),
                                            float(uset(OWNER_CHAT_ID, "SL_PCT") or 0))
        if not _ok:
            await broadcast(f"🛑 <b>Live: ${sym} пропущен</b> — {_why}", to=live_owner())
            return
        res = await trader.buy(http, rpc, mint, buy_sol, slippage_bps, priority_lamports,
                               max_impact_pct=float(LIVE.get("max_impact_pct", 10.0)))
        async with _live_buy_lock:
            LIVE["spent"] += float(res["spent_sol"])
            _live_buy_reservations.pop(mint, None)
            reserved = False
            live_save()
        trade["live"] = {"status": "open", "spent_sol": res["spent_sol"], "got_sol": 0.0, "qty0": res["out_raw"],
                         "tp_done": [], "tp_pending": [], "sigs": [res["sig"]]}
        save_trades()
        db.audit("bot", "live_buy", f"{mint} {res['spent_sol']} SOL {res['sig']}")
        live_spawn(record_exec(res, "buy", mint))
        live_spawn(live_fix_qty0(trade, res, mint))
        await broadcast(f"💸 <b>Live: куплено ${sym}</b> на {res['spent_sol']:g} SOL\n"
                        f"<a href=\"https://solscan.io/tx/{res['sig']}\">Транзакция</a>\n<code>{mint}</code>", to=live_owner())
    except Exception as exc:
        log.exception("live_buy")
        err = str(exc)
        if "Нет подтверждения за 60 с" in err and ":" in err:
            # The RPC may have accepted the transaction even though confirmation timed out.
            # Freeze this mint/slot and reserve the budget until manual on-chain reconciliation.
            sig = err.rsplit(":", 1)[-1].strip()
            trade["live"] = {"status": "pending_confirmation", "spent_sol": float(LIVE["buy_sol"]),
                             "got_sol": 0.0, "qty0": 0, "tp_done": [], "tp_pending": [], "sigs": [sig]}
            LIVE["spent"] += float(LIVE["buy_sol"])
            live_save()
            save_trades()
            db.audit("bot", "live_buy_pending", f"{mint} {sig}")
            await broadcast(f"⚠️ <b>Live: статус покупки ${sym} неизвестен</b>. Не повторяю покупку автоматически. Проверь баланс и <a href=\"https://solscan.io/tx/{sig}\">Solscan</a>.", to=live_owner())
        else:
            await broadcast(f"❌ <b>Live: покупка ${sym} не удалась</b>: {err[:300]}\nПеред повтором проверь историю транзакций кошелька.", to=live_owner())
    finally:
        if reserved:
            async with _live_buy_lock:
                _live_buy_reservations.pop(mint, None)

async def live_fix_qty0(trade: dict, res: dict, mint: str) -> None:
    """Replace the quoted qty0 with the confirmed fill from the transaction. Falls back to the quote (marked)."""
    lv = trade.get("live")
    try:
        actual = await trader.fetch_actual(rpc, res["sig"], mint, "buy")
    except Exception:
        actual = None
    if not isinstance(lv, dict):
        return
    if actual and actual > 0 and not lv.get("tp_done"):
        lv["qty0"] = int(actual)
        lv["qty0_source"] = "fill"
    else:
        lv["qty0_source"] = "quote"
    save_trades()

async def record_exec(res: dict, side: str, mint: str) -> None:
    """Execution Quality: квота против факта по подтверждённой транзакции. Только запись, ошибки не влияют на торговлю."""
    try:
        q = res.get("quote") or {}
        actual = await trader.fetch_actual(rpc, res["sig"], mint, side)
        quoted = q.get("quoted")
        note = "" if actual is not None else "факт не прочитан из транзакции"
        with db._lock:
            db.db().execute(
                "INSERT INTO exec_quality(ts,side,mint,sig,quoted,actual,slip_pct,impact_pct,slippage_bps,note) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (db.now(), side, mint, res["sig"], quoted, actual, execq.slip_pct(quoted, actual),
                 q.get("impact_pct"), q.get("slippage_bps"), note))
    except Exception:
        log.exception("record_exec")

def exec_quality_text() -> str:
    with db._lock:
        rows = [dict(r) for r in db.db().execute("SELECT * FROM exec_quality ORDER BY id DESC LIMIT 200")]
    if not rows:
        return "❔ Execution Quality: реальных Live-сделок с записью исполнения пока нет."
    out = ["⚙️ <b>Execution Quality (Live)</b>"]
    for side, title in (("buy", "<b>Покупки:</b>"), ("sell", "<b>Продажи:</b>")):
        sm = execq.summarize([r for r in rows if r["side"] == side])
        if not sm["total"]:
            continue
        line = f"{title} сделок {sm['total']}, измерено {sm['measured']}, не прочитано {sm['unknown']}"
        if sm["measured"]:
            line += f"\nпроскальзывание факт/квота: среднее {sm['avg_slip']:+.2f}%, худшее {sm['worst_slip']:+.2f}%, медиана {sm['median_slip']:+.2f}%"
        if "avg_impact" in sm:
            line += f"\nценовое влияние по квоте: в среднем {sm['avg_impact']:.2f}%"
        out.append(line)
    out.append("Плюс = исполнение хуже квоты Jupiter. Не прочитанное из транзакции считается неизвестным, не нулём.")
    return "\n".join(out)

@dp.message(Command("execq"))
async def execq_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    await message.answer(exec_quality_text(), parse_mode="HTML")

async def live_sell(trade: dict, share_of_initial_pct: float | None, reason: str, tp_idx: int | None = None) -> None:
    """Продажа доли от начальной позиции (share=None: всё, что есть на кошельке). Повторяет с удвоенным проскальзыванием."""
    lv, sym, mint = trade.get("live"), trade["symbol"], trade["mint"]
    if not isinstance(lv, dict) or lv.get("status") != "open" or lv.get("selling"):
        return
    lv["selling"] = True
    try:
        bal = await trader.token_balance_raw(rpc, mint)
        amount = bal if share_of_initial_pct is None else min(bal, int(lv["qty0"] * share_of_initial_pct / 100))
        if amount <= 0:
            if share_of_initial_pct is None:
                lv["status"] = "closed"
            return
        last_exc: Exception | None = None
        for bps in (_live_bps(), min(5000, _live_bps() * 2)):
            try:
                res = await trader.sell(http, rpc, mint, amount, bps, _live_prio())
                break
            except Exception as exc:
                last_exc = exc
        else:
            raise last_exc or RuntimeError("sell failed")
        lv["got_sol"] += res["got_sol"]
        lv["sigs"].append(res["sig"])
        if tp_idx is not None:
            lv.setdefault("tp_done", []).append(tp_idx)
            lv["tp_pending"] = [x for x in lv.get("tp_pending", []) if x != tp_idx]
        if share_of_initial_pct is None or amount >= bal:
            lv["status"] = "closed"
            lv["pnl_sol"] = round(lv["got_sol"] - lv["spent_sol"], 6)
            lv["closed_day"] = datetime.now(timezone.utc).date().isoformat()
        save_trades()
        db.audit("bot", "live_sell", f"{mint} {reason} {res['got_sol']:.6f} SOL {res['sig']}")
        live_spawn(record_exec(res, "sell", mint))
        tail = f"\nИтог: {lv['got_sol']:.4f} SOL из {lv['spent_sol']:g} SOL ({lv['pnl_sol']:+.4f})" if lv["status"] == "closed" else ""
        await broadcast(f"💰 <b>Live: продано ${sym}</b> ({reason}) за {res['got_sol']:.4f} SOL{tail}\n"
                        f"<a href=\"https://solscan.io/tx/{res['sig']}\">Транзакция</a>", to=live_owner())
    except Exception as exc:
        log.exception("live_sell")
        await broadcast(f"❌ <b>Live: продажа ${sym} не удалась</b> ({reason}): {str(exc)[:300]}\n"
                        f"Токен остался на кошельке, продай вручную: <code>{mint}</code>", to=live_owner())
    finally:
        lv["selling"] = False
        if tp_idx is not None:
            lv["tp_pending"] = [x for x in lv.get("tp_pending", []) if x != tp_idx]
        close_requested = lv.pop("close_requested", None)
        save_trades()
        if close_requested and lv.get("status") == "open":
            live_spawn(live_sell(trade, None, close_requested))

def live_tp(t: dict, pct: float) -> None:
    """Проверяет уровни на каждом цикле: неудачная фиксация будет повторена позже."""
    tr = t["trade"]
    lv = tr.get("live")
    if not isinstance(lv, dict) or lv.get("status") != "open" or lv.get("selling"):
        return
    done = set(lv.get("tp_done", []))
    pending = set(lv.get("tp_pending", []))
    if pct <= -float(LIVE["sl_pct"]):
        live_close(t, "SL")
        return
    if pct >= float(LIVE["tp3_pct"]):
        live_close(t, "TP3")
        return
    for idx, tp, share in ((1, float(LIVE["tp1_pct"]), PAPER_TP1_SELL_PCT), (2, float(LIVE["tp2_pct"]), PAPER_TP2_SELL_PCT)):
        if pct >= tp and idx not in done and idx not in pending and share > 0:
            lv.setdefault("tp_pending", []).append(idx)
            save_trades()
            live_spawn(live_sell(tr, share, f"TP{idx}", tp_idx=idx))
            return  # serialize TP sells; the next threshold is checked on the next market tick

def live_close(t: dict, reason: str) -> None:
    lv = t["trade"].get("live")
    if isinstance(lv, dict) and lv.get("status") == "open":
        if lv.get("selling"):
            # Do not lose a stop/close request while a partial TP sale is in flight.
            lv["close_requested"] = reason
            save_trades()
        else:
            live_spawn(live_sell(t["trade"], None, reason))

def live_text() -> str:
    on = live_active()
    lines = [f"💸 <b>Live Trading</b>: {'ВКЛЮЧЕНА' if on else 'выключена'}"]
    if trader.configured():
        lines.append(f"Кошелёк: <code>{trader.address()}</code>")
    else:
        lines.append(f"⚠️ {trader.key_error()}. Добавь переменную SOLANA_PRIVATE_KEY (ключ отдельного кошелька только под бота).")
    if not SOLANA_RPC_URL:
        lines.append("⚠️ Нужен SOLANA_RPC_URL, ALCHEMY_API_KEY или HELIUS_API_KEY.")
    lines += [f"Покупка: {LIVE['buy_sol']:g} SOL на сигнал, проскальзывание {LIVE['slippage_pct']:g}%, приоритетная комиссия {LIVE['priority_sol']:g} SOL",
              f"Защита входа: покупка отклоняется при ценовом влиянии выше {LIVE.get('max_impact_pct', 10.0):g}% и при аварийной остановке (RISK_KILL_SWITCH)",
              f"Лимиты: не более {LIVE['max_open']} открытых позиций, {LIVE['daily_limit_sol']:g} SOL в сутки (сегодня {LIVE['spent'] if LIVE['day'] == datetime.now(timezone.utc).strftime('%Y-%m-%d') else 0:g})",
              f"Открыто сейчас: {live_open_count()}. Продажи по TP1 +{LIVE['tp1_pct']:g}% / TP2 +{LIVE['tp2_pct']:g}% ({PAPER_TP1_SELL_PCT:g}% и {PAPER_TP2_SELL_PCT:g}% позиции), остаток на TP3 +{LIVE['tp3_pct']:g}% / SL -{LIVE['sl_pct']:g}% / по таймеру.",
              "Команды: /live on, /live off, /live set buy_sol|slippage_pct|priority_sol|max_open|daily_limit_sol|max_impact_pct &lt;число&gt;",
              "⚠️ Реальные деньги. Свопы мем-токенов могут не пройти, дать худшую цену (MEV) или токен окажется honeypot. Не гарантия прибыли. Держи на кошельке только сумму, которую готов потерять."]
    return "\n".join(lines)

def live_audit_state() -> dict:
    bdir = os.path.join(DATA_DIR, "backups")
    try:
        backup_ok = os.path.isdir(bdir) and bool(os.listdir(bdir))
    except OSError:
        backup_ok = False
    return {"allowed": LIVE_TRADING_ALLOWED, "enabled": bool(LIVE["enabled"]), "key_configured": trader.configured(),
            "key_in_env": bool(os.getenv("SOLANA_PRIVATE_KEY", "").strip()), "key_in_panel": bool(db.kv_get("solana_key")),
            "encryption_key_set": bool(os.getenv("SOLANA_KEY_ENCRYPTION_KEY", "").strip()), "rpc_set": bool(SOLANA_RPC_URL),
            "owner_set": bool(OWNER_CHAT_ID), "rugcheck_required": bool(scan_cfg(OWNER_CHAT_ID).get("RUGCHECK_REQUIRED")),
            "min_lp_locked_pct": LIVE_MIN_LP_LOCKED_PCT, "buy_sol": float(LIVE["buy_sol"]),
            "daily_limit_sol": float(LIVE["daily_limit_sol"]), "max_open": int(LIVE["max_open"]),
            "slippage_pct": float(LIVE["slippage_pct"]), "max_impact_pct": float(LIVE.get("max_impact_pct", 0) or 0),
            "kill_switch": bool(uset(OWNER_CHAT_ID, "RISK_KILL_SWITCH")),
            "pending_confirmation": sum(1 for t in TRADES if isinstance(t.get("live"), dict)
                                        and t["live"].get("status") == "pending_confirmation"),
            "backup_ok": backup_ok}

def live_audit_text() -> str:
    r = live_audit.audit(live_audit_state())
    icon = {"OK": "🟢", "WARN": "🟡", "FAIL": "🔴", "INFO": "⚪"}
    c = r["counts"]
    lines = [f"🔍 <b>Аудит Live: {r['overall']}</b> · FAIL {c['FAIL']}, WARN {c['WARN']}, OK {c['OK']}"]
    lines += [f"{icon[x['status']]} {html.escape(x['text'])}" for x in r["rows"] if x["status"] != "INFO"]
    lines.append(html.escape(r["note"]))
    return "\n".join(lines)

@dp.message(Command("liveaudit"))
async def liveaudit_command(message: Message):
    if not is_owner(message.chat.id):
        return
    await message.answer(live_audit_text(), parse_mode="HTML")

@dp.message(Command("live"))
async def live_command(message: Message):
    if not is_owner(message.chat.id):
        if is_allowed(message.chat.id):
            await message.answer(_cmd_lang("Команда /live доступна только владельцу бота.", "/live is available to the bot owner only."))
        return
    parts = (message.text or "").split()
    sub = parts[1].lower() if len(parts) > 1 else ""
    if sub == "on":
        if not LIVE_TRADING_ALLOWED:
            await message.answer("Live Trading заблокирован: проект работает в режиме Paper Trading. Для отдельного допуска требуется LIVE_TRADING_ALLOWED=true в окружении после самостоятельного аудита и тестирования.")
            return
        if not trader.configured() or not SOLANA_RPC_URL:
            await message.answer(live_text(), parse_mode="HTML")
            return
        LIVE["enabled"] = True
        live_save(); db.audit("owner", "live_on", "")
        await message.answer("Live включена: следующие сигналы будут куплены за реальные SOL.\n\n" + live_text(), parse_mode="HTML")
        return
    if sub == "off":
        LIVE["enabled"] = False
        live_save(); db.audit("owner", "live_off", "")
        await message.answer("Live выключена. Открытые позиции продолжат закрываться по TP/SL.")
        return
    if sub == "set" and len(parts) == 4 and parts[2] in LIVE_LIMITS:
        lo, hi = LIVE_LIMITS[parts[2]]
        try:
            val = float(parts[3])
        except ValueError:
            val = float("nan")
        if not lo <= val <= hi:
            await message.answer(f"{parts[2]}: допустимо от {lo:g} до {hi:g}")
            return
        LIVE[parts[2]] = int(val) if parts[2] == "max_open" else val
        live_save(); db.audit("owner", "live_set", f"{parts[2]}={val}")
    await message.answer(live_text(), parse_mode="HTML")

async def dq_pass() -> None:
    """Data Quality Monitor: один алерт при сбое источника или зависшего цикла и один при восстановлении."""
    DQ.expect_beat("scan_loop", max(600, SCAN_INTERVAL * 8))
    DQ.expect_beat("track_loop", 300)
    now = time.time()
    for r in DQ.report()["sources"] + DQ.report()["loops"]:
        key = r["name"]
        if key == "solana-rpc":
            continue  # RPC необязателен (лимиты 429 публичных узлов), состояние видно в /health
        if r["status"] == "DOWN" and now - DQ_ALERTED.get(key, 0) > 1800:
            DQ_ALERTED[key] = now
            await broadcast(f"🔴 <b>Data Quality: {key} — сбой</b>\n{r['note']}\n"
                            "Пока источник недоступен, оценки по нему будут UNKNOWN, а не «безопасно».", to=live_owner(), flag="DQ_ALERTS")
        elif r["status"] == "OK" and key in DQ_ALERTED:
            DQ_ALERTED.pop(key, None)
            await broadcast(f"🟢 <b>Data Quality: {key} — снова в норме</b>\n{r['note']}", to=live_owner(), flag="DQ_ALERTS")

async def emergency_exit(mint: str, reason: str, flag: str, why: str) -> None:
    """Полный выход из сделки по опасному событию (вывод ликвидности, продажа дева) у тех получателей,
    у кого включён флаг. Закрывает paper-позицию, у владельца ещё и Live (полная продажа). Остальные не затрагиваются."""
    t = tracked.get(mint)
    if not t:
        return
    tr = t["trade"]
    pct = number(tr.get("last_pct"))
    us_all = tr.setdefault("u", {})
    changed = False
    for uid in list(tr.get("recipients") or us_all):
        uid = str(uid)
        us = us_all.setdefault(uid, {"hits": list(tr.get("hits", [])), "closed": None})
        if us["closed"] or not uset(uid, flag):
            continue
        us.update(closed=reason, exit_pct=round(pct, 1))
        paper_close(t, reason, uid)
        if is_owner(uid):
            close_trade(t, reason, pct, final=False)
            live_close(t, reason)
        changed = True
        try:
            total = user_view(tr, uid)[1]
            await broadcast(f"🚨 <b>Авто-выход: {t['name']} (${t['symbol']})</b>\nОстаток вышел по {fmt_pct(pct)} от входа, итог сделки с учётом тейков: <b>{fmt_pct(total)}</b>\n{why}\n"
                            f"Сделка закрыта полностью.\n💬 <i>{html.escape(quotes.quote(total))}</i>\n<code>{mint}</code>", to=[uid])
        except Exception:
            log.exception("emergency_exit notify")
    if changed:
        save_trades()

def close_trade(t: dict, reason: str, pct: float, final: bool = True) -> None:
    """Закрытие сделки у владельца (final=False: другие пользователи ещё следят) или полное (final=True)."""
    paper_close(t, reason, OWNER_CHAT_ID)
    if reason == "EXPIRED":  # у Live свои TP/SL, закрываем только по таймеру
        live_close(t, reason)
    tr = t["trade"]
    if final:
        for uid in (tr.get("paper_u") or {}):
            paper_close(t, reason, uid)
    if tr.get("status") == "closed":
        return
    tr.update(status="closed", reason=reason, exit_pct=round(pct, 1),
              closed_at=datetime.now(timezone.utc).isoformat())
    try:
        intel.set_dev_outcome(tr["mint"], "SL" if reason == "SL" else "WIN" if pct > 0 else "FLAT")
    except Exception:
        log.exception("set_dev_outcome")

def wallet_state(tr: dict, uid: Any) -> dict:
    """Доли кошельков пользователя среди холдеров на прошлой проверке."""
    if is_owner(uid):
        return tr.setdefault("wallets_in", {})
    return tr.setdefault("wallets_in_u", {}).setdefault(str(uid), {})

def set_wallet_state(tr: dict, uid: Any, value: dict) -> None:
    if is_owner(uid):
        tr["wallets_in"] = value
    else:
        tr.setdefault("wallets_in_u", {})[str(uid)] = value

async def wallet_watch_pass() -> None:
    """Dev Wallet / Whale Tracker: сравнивает снимки RugCheck по открытым сделкам (у каждого пользователя свои кошельки)."""
    for mint, t in list(tracked.items())[-15:]:
        tr = t["trade"]
        report = await rug_report(mint, fresh=True)
        if not report:
            continue
        rec = tr.get("recipients") or [str(i) for i in recipients()]
        label = f"{t['name']} (${t['symbol']})"
        bal0, bal = tr.get("creator_balance", 0), number(report.get("creatorBalance"))
        if bal0 > 0 and bal <= bal0 * 0.5 and not tr.get("dev_alert"):
            tr["dev_alert"] = True
            await emergency_exit(mint, "DEV_SELL", "EXIT_ON_DEV_SELL", f"Дев продал: баланс создателя {bal0:,.0f} → {bal:,.0f}")
            to = [str(u) for u in rec if uset(u, "DEV_TRACK_TX")]  # предупреждение о деве — только получателям этой монеты
            if to:
                await send_alert("DEV_SELL", mint, f"🔴 <b>Дев продаёт {label}</b>\nБаланс создателя упал с {bal0:,.0f} до {bal:,.0f}\n"
                                 f"<a href=\"{t['url']}\">Открыть пару</a>\n<code>{mint}</code>", signal="dev_sell", to=to)
        for uid in rec:
            W = wallets_of(uid)
            if not W:
                continue
            before, now = wallet_state(tr, uid), holder_pcts(report, W)
            # раньше эти алерты шли независимо от настроек: теперь «умные» уважают SMART_TRACK_TX, дев-кошельки DEV_TRACK_TX
            if not uset(uid, "SMART_TRACK_TX"):
                now_send = {n: p for n, p in now.items() if "dev" in n.lower() and uset(uid, "DEV_TRACK_TX")}
                before_send = {n: p for n, p in before.items() if n in now_send or ("dev" in n.lower() and uset(uid, "DEV_TRACK_TX"))}
            else:
                now_send, before_send = now, before
            for name, pct in now_send.items():
                if name not in before_send:
                    await broadcast(f"🐋 <b>Кошелёк {name}</b> вошёл в топ-холдеры {label}: {pct:.1f}%\n<code>{mint}</code>", to=[uid])
                elif pct <= before_send[name] * 0.5:
                    await broadcast(f"🐋 <b>Кошелёк {name}</b> продаёт {label}: {before_send[name]:.1f}% → {pct:.1f}%\n<code>{mint}</code>", to=[uid])
            for name in before_send:
                if name not in now:
                    await broadcast(f"🐋 <b>Кошелёк {name}</b> вышел из топ-холдеров {label}\n<code>{mint}</code>", to=[uid])
            set_wallet_state(tr, uid, now)
        tr["creator_balance"] = bal or bal0
    save_trades()

def watch_levels(uid: Any = None) -> list[float]:
    pct = uset(uid, "WATCH_ALERT_PCT") if uid is not None else WATCH_ALERT_PCT
    return sorted(set(adv.WATCH_LEVELS) | {pct})

def all_watchlists() -> dict[str, dict[str, dict]]:
    out = {str(OWNER_CHAT_ID): WATCH}
    for uid, w in USER_WATCH.items():
        if w and is_allowed(uid):
            out[uid] = w
    return out

async def watch_pass() -> None:
    """Watchlist 2.0: у каждого пользователя свой список, свои пороги; алерт уходит только владельцу списка."""
    lists = all_watchlists()
    prices: dict[str, tuple[float, float | None]] = {}
    for mint in {m for w in lists.values() for m in w}:
        dex = await get_dex_data(mint)
        price = number((dex or {}).get("priceUsd"))
        if price:
            prices[mint] = (price, number(((dex or {}).get("liquidity") or {}).get("usd")) or None)
    for uid, wlist in lists.items():
        for mint, w in list(wlist.items()):
            if mint not in prices:
                continue
            price, liq = prices[mint]
            w["last"] = price
            if price > number(w.get("peak")):
                w["peak"], w["peak_at"] = price, datetime.now(timezone.utc).isoformat()
            if liq:
                w["liq"] = liq
            for ev in adv.watch_events(w, price, liq if uset(uid, "WATCH_LIQ_ALERTS") else None, watch_levels(uid)):
                arrow = "📈" if ev["dir"] > 0 else "📉"
                if ev["type"] == "price":
                    text = (f"⭐ {arrow} <b>{w['name']} (${w['symbol']})</b> {fmt_pct(ev['move'])} (порог {ev['level']:g}%) → ${fmt_price(price)}\n"
                            f"С момента добавления: {fmt_pct((price / w['price0'] - 1) * 100)}\n")
                else:
                    text = (f"⭐ 💧 <b>{w['name']} (${w['symbol']})</b> ликвидность {fmt_pct(ev['move'])} (порог {ev['level']:g}%): "
                            f"${ev['ref']:,.0f} → ${ev['liq']:,.0f}\n")
                    if ev["dir"] < 0 and ev["level"] >= 30:
                        text += "Резкое снижение ликвидности: возможный риск, проверь /check.\n"
                try:
                    await bot.send_message(int(uid), text + f"<a href=\"{w['url']}\">Открыть пару</a>",
                                           parse_mode="HTML", disable_web_page_preview=True)
                    adv.log_alert("WATCH", mint, text)
                except Exception as exc:
                    log.warning("Watch alert error (%s): %s", uid, exc)
    if any(lists.values()):
        save_trades()

LIQ_STATE: dict[str, dict] = {}
LIQ_CONFIRM: dict[str, bool] = {}
BREAKOUT_ALERTED: dict[str, float] = {}

async def migration_check(mint: str) -> None:
    """Один алерт на каждый новый пул токена; повторы подавляются таблицей migrations."""
    for ev in intel.migration_events(mint, await get_dex_pairs(mint)):
        t = tracked.get(mint)
        name = f"{t['name']} (${t['symbol']})" if t else mint[:8] + "…"
        await broadcast(
            f"🔀 <b>Миграция {name}</b>\n{ev['from']} (${ev['from_liq']:,.0f}) → {ev['to']} (${ev['liquidity']:,.0f})\n"
            f"Новый пул учтён без повторного сигнала.\n"
            f"<a href=\"{ev['url'] or 'https://dexscreener.com/solana/' + ev['pair']}\">Открыть пул</a>\n<code>{mint}</code>",
            to=mint_audience(mint))

async def intel_pass(tick: int) -> None:
    """Liquidity Monitor, Breakout Detector и Token Migration Tracker по открытым сигналам."""
    for mint, t in list(tracked.items())[-15:]:
        label = f"{t['name']} (${t['symbol']})"
        aud = mint_audience(mint)
        if not aud:
            continue
        try:
            dex = await get_dex_data(mint)
            liq = number(((dex or {}).get("liquidity") or {}).get("usd"))
            lp = None
            if tick % 5 == 0:
                lp_report = await rug_report(mint, fresh=True)
                if lp_report:
                    ar = anti_rug2.analyze(lp_report, liquidity_usd=liq or None)
                    if ar.get("status") == "RISK":
                        details = "; ".join((ar.get("notes") or [])[:4]) or "обнаружены критические признаки"
                        await send_alert(
                            "ANTI_RUG", mint,
                            f"🛡️ <b>Anti-Rug 2.0: высокий риск — {label}</b>\n"
                            f"Risk Score: {ar.get('score') if ar.get('score') is not None else 'UNKNOWN'}/100 | "
                            f"Coverage: {ar.get('coverage', 0)}%\n{details}\n"
                            "⚠️ Эвристическая оценка по доступному отчёту, не доказательство мошенничества.\n"
                            f"<a href=\"{t['url']}\">Открыть пару</a>\n<code>{mint}</code>",
                            cooldown=6 * 3600, to=aud,
                        )
                ms = (lp_report or {}).get("markets") or []
                if ms:
                    lp = max(number(((m or {}).get("lp") or {}).get("lpLockedPct")) for m in ms)
            prev = LIQ_STATE.get(mint)
            if liq:
                events = intel.liquidity_events(prev, liq, lp if lp is not None else (prev or {}).get("lp"))
                # Падение ликвидности подтверждается вторым замером подряд: источники иногда отдают другую пару
                # (как у ANT: -97% и +3563% по кругу), и по одному такому скачку нельзя выходить из сделки.
                if any(k in {"REMOVED", "DRAIN"} for k, _ in events):
                    if not LIQ_CONFIRM.get(mint):
                        LIQ_CONFIRM[mint] = True
                        continue
                else:
                    LIQ_CONFIRM.pop(mint, None)
                for kind, text in events:
                    icon = "🔴" if kind in {"REMOVED", "DRAIN", "LP_UNLOCK"} else "💧"
                    msg = (f"{icon} <b>Liquidity Monitor: {label}</b>\n{text}\n"
                           f"<a href=\"{t['url']}\">Открыть пару</a>\n<code>{mint}</code>")
                    if kind in {"REMOVED", "LP_UNLOCK"} and LIVE_EXIT_ON_LIQ_REMOVAL:
                        tr = t.get("trade") or {}
                        if isinstance(tr.get("live"), dict) and tr["live"].get("status") == "open":
                            msg += "\n🚨 Live: аварийная продажа позиции"
                            live_spawn(live_sell(tr, None, "liq_removed"))
                    if kind in {"REMOVED", "DRAIN", "LP_UNLOCK"}:
                        await emergency_exit(mint, "LIQ_REMOVAL", "EXIT_ON_LIQ_REMOVAL", text)
                        await send_alert("LIQ_REMOVAL", mint, msg, cooldown=1800,
                                         signal="lp_unlock" if kind == "LP_UNLOCK" else "liq_removed", to=aud)
                    else:
                        await broadcast(msg, to=aud)
                LIQ_STATE[mint] = {"liq": liq, "peak": max((prev or {}).get("peak", 0), liq),
                                   "lp": lp if lp is not None else (prev or {}).get("lp")}
            if tick % 5 == 0:
                await migration_check(mint)
                pool = t["trade"].get("pool")
                now = asyncio.get_event_loop().time()
                if pool and now - BREAKOUT_ALERTED.get(mint, -1e9) > 3600:
                    attrs = ((await get_json(f"{intel.GECKO}/pools/{pool}")).get("data") or {}).get("attributes")
                    b = await intel.breakout_check(get_json, pool, attrs)
                    if b["status"] == "BREAKOUT":
                        BREAKOUT_ALERTED[mint] = now
                        await send_alert("BREAKOUT", mint, f"🟢 <b>Breakout Detector: {label}</b>\n" + "; ".join(b["notes"]) +
                                         f"\n⚠️ Признак ускорения, не гарантия роста.\n<a href=\"{t['url']}\">Открыть пару</a>\n<code>{mint}</code>", cooldown=0, to=aud)
        except GeckoCooldown:
            pass
        except aiohttp.ClientResponseError as exc:
            if exc.status == 429:
                log.warning("intel_pass: GeckoTerminal 429 для %s, повтор в следующем проходе", mint)
            else:
                log.exception("Ошибка intel_pass для %s", mint)
        except Exception:
            log.exception("Ошибка intel_pass для %s", mint)

async def send_card(uid: Any, t: dict, pct: float, mins: float, caption: str) -> bool:
    """Карточка результата (мем с цитатой, от +10000% — с девушками) одному пользователю. False, если не вышло."""
    if not bot:
        return False
    try:
        import pnl_card
        peak = max(number((t.get("trade") or {}).get("max_pct")), pct)
        age = f"{int(mins // 60)}h {int(mins % 60)}m" if mins >= 60 else f"{int(mins)}m"
        card = await asyncio.to_thread(pnl_card.render, t["name"], t["symbol"], peak, "", "", age, None, pct)
        await bot.send_photo(int(uid), BufferedInputFile(card, filename="gain.jpg"))
        return True
    except Exception:
        log.exception("send_card")
        return False

async def track_loop():
    tick = 0
    while True:
        await asyncio.sleep(60)
        tick += 1
        now = datetime.now(timezone.utc)
        changed = False
        for mint, t in list(tracked.items()):
            tr = t["trade"]
            if not t["price"]:
                continue
            if tr.get("recipients") is None:  # старая сделка: адресаты = те, кто есть сейчас
                tr["recipients"] = [str(i) for i in recipients()]
            rec = tr["recipients"]
            us_all = tr.setdefault("u", {})
            for uid in rec:
                us_all.setdefault(uid, {"hits": list(tr.get("hits", [])), "closed": None})
            dex_now = await get_dex_data(mint)
            price = number((dex_now or {}).get("priceUsd"))
            pct = tr.get("last_pct", 0.0)
            if price:
                t["last"] = price
                t["liq"] = number(((dex_now or {}).get("liquidity") or {}).get("usd")) or t.get("liq", 0.0)
                pct = (price / t["price"] - 1) * 100
                t["max_pct"] = max(t.get("max_pct", 0), pct)
                tr.update(last=price, last_pct=round(pct, 1), max_pct=round(t["max_pct"], 1))
                for uid in rec:
                    us = us_all[uid]
                    if us["closed"]:
                        continue
                    tps = user_tp(uid)
                    sl = uset(uid, "SL_PCT")
                    for step in sorted(set(GAIN_STEPS) | set(tps)):
                        if pct >= step and step not in us["hits"]:
                            us["hits"].append(step)
                            if step not in t["notified"]:
                                t["notified"].add(step)
                                tr["hits"] = sorted(t["notified"])
                                if step >= tps[0]:
                                    try:
                                        intel.record_token_hit(mint)
                                    except Exception:
                                        log.exception("record_token_hit")
                            paper_tp(t, step, price, uid)
                            tag = next((f"🎯 TP{i + 1}" for i, v in enumerate(tps) if v == step), "🚀")
                            mins = (now - t["found_at"]).total_seconds() / 60
                            gain_text = (f"{tag} <b>{t['name']} (${t['symbol']})</b> {fmt_pct(pct)} с момента находки\n"
                                         f"Найден: ${fmt_price(t['price'])} → сейчас ${fmt_price(price)}\n"
                                         f"Прошло: {mins:.0f} мин.\n"
                                         f"💬 <i>{html.escape(quotes.quote(pct))}</i>\n"
                                         f"<a href=\"{t['url']}\">Открыть пару</a>\n<code>{mint}</code>")
                            if step >= 100 and not await send_card(uid, t, pct, mins, gain_text):
                                await broadcast(gain_text, to=[uid])
                            elif step < 100:
                                await broadcast(gain_text, to=[uid])
                    trail = number(uset(uid, "TRAIL_PCT"))
                    peak = number(t.get("max_pct"))
                    trail_hit = (trail > 0 and tps[0] in us["hits"] and pct > -sl
                                 and 100 + pct <= (100 + peak) * (1 - trail / 100))
                    reason = "TP3" if pct >= tps[2] else "SL" if pct <= -sl else "TRAIL" if trail_hit else None
                    if reason:
                        if reason == "TRAIL":
                            await broadcast(f"📉 <b>Trailing Stop: {t['name']} (${t['symbol']})</b>\nПик {fmt_pct(peak)}, откат на {trail:g}% → выход по {fmt_pct(pct)}\n"
                                            f"💬 <i>{html.escape(quotes.quote(pct))}</i>\n<code>{mint}</code>", to=[uid])
                        if reason == "SL":
                            await broadcast(f"🛑 <b>Stop Loss: {t['name']} (${t['symbol']})</b> {fmt_pct(pct)}\n"
                                            f"Вход ${fmt_price(t['price'])} → ${fmt_price(price)}\n"
                                            f"💬 <i>{html.escape(quotes.quote(pct))}</i>\n<code>{mint}</code>", to=[uid])
                        us.update(closed=reason, exit_pct=round(pct, 1))
                        paper_close(t, reason, uid)
                        if is_owner(uid):
                            close_trade(t, reason, pct, final=False)
                        changed = True
                # Live TP checks run every polling cycle, so a failed sell is retried on the next quote.
                live_tp(t, pct)
            if (now - t["found_at"]).total_seconds() > TRACK_HOURS * 3600:
                for uid in rec:
                    if not us_all[uid]["closed"]:
                        us_all[uid].update(closed="EXPIRED", exit_pct=tr.get("last_pct", 0.0))
                        paper_close(t, "EXPIRED", uid)
                        if is_owner(uid):
                            close_trade(t, "EXPIRED", tr.get("last_pct", 0.0), final=False)
                live_close(t, "EXPIRED")
            _lv = tr.get("live")
            if all(us_all[uid]["closed"] for uid in rec) and not (isinstance(_lv, dict) and _lv.get("status") == "open"):
                close_trade(t, next((us_all[u]["closed"] for u in reversed(rec)), "EXPIRED"), pct)
                tracked.pop(mint, None)
                changed = True
        paper_events = await paper_flush()
        DQ.beat("track_loop")
        try:
            await refresh_market_state()
        except Exception:
            log.exception("refresh_market_state")
        if changed or paper_events or tick % 5 == 0:
            save_trades()
        try:
            await dq_pass()
            if tick % 5 == 0:
                await wallet_watch_pass()
                await refresh_rejected_candidates()
            if INTEL_ENABLED:
                await intel_pass(tick)
            await watch_pass()
            if tick % 3 == 0:
                await watch_trades_pass()
        except Exception:
            log.exception("Ошибка проверки кошельков / watchlist")

def update_market(payload: dict, included: dict) -> None:
    pools = payload.get("data", [])
    rows, words, vols = [], {}, {}
    for pool in pools:
        name, symbol, mint = extract_base_token(pool, included)
        attrs = pool.get("attributes", {})
        rows.append({"name": name, "symbol": symbol, "mint": mint, "volume": number((attrs.get("volume_usd") or {}).get("m5")),
                     "liq": number(attrs.get("reserve_in_usd")),
                     "buys": number((((attrs.get("transactions") or {}).get("m5")) or {}).get("buys")),
                     "sells": number((((attrs.get("transactions") or {}).get("m5")) or {}).get("sells")), "pool": attrs.get("address", "")})
        for w in set(re.split(r"[^a-z0-9]+", f"{name} {symbol}".lower())):
            if len(w) >= 3 and w not in {"the", "coin", "token", "sol", "solana", "for", "and"}:
                words[w] = words.get(w, 0) + 1
                vols[w] = vols.get(w, 0.0) + rows[-1]["volume"]
    if rows:
        rows.sort(key=lambda r: r["volume"], reverse=True)
        MARKET.update(
            updated=datetime.now(timezone.utc).isoformat(), pools=len(rows),
            volume_m5=sum(r["volume"] for r in rows), avg_liq=sum(r["liq"] for r in rows) / len(rows),
            buys=sum(r["buys"] for r in rows), sells=sum(r["sells"] for r in rows),
            top=rows[:5], words=[w for w, c in sorted(words.items(), key=lambda x: -x[1]) if c >= 2][:8],
            narratives=[{"word": w, "count": c, "volume": vols[w]}
                        for w, c in sorted(words.items(), key=lambda x: (-x[1], -vols[x[0]])) if c >= 2][:8],
        )

async def rpc(method: str, params: list) -> Any:
    assert http is not None
    t0 = time.monotonic()
    try:
        async with http.post(SOLANA_RPC_URL, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) as r:
            if r.status == 429:
                DQ.record("solana-rpc", False, time.monotonic() - t0, 429)
                await asyncio.sleep(2)
                raise RuntimeError("RPC 429")
            r.raise_for_status()
            data = await r.json()
    except RuntimeError:
        raise
    except Exception:
        DQ.record("solana-rpc", False, time.monotonic() - t0, None)
        raise
    DQ.record("solana-rpc", not data.get("error"), time.monotonic() - t0, 200)
    if data.get("error"):
        raise RuntimeError(str(data["error"])[:200])
    return data.get("result")

def token_deltas(tx: dict, owner: str) -> dict[str, float]:
    meta = (tx or {}).get("meta") or {}
    def amounts(key: str) -> dict[str, float]:
        out: dict[str, float] = {}
        for b in meta.get(key) or []:
            if b.get("owner") == owner:
                out[b["mint"]] = out.get(b["mint"], 0.0) + number((b.get("uiTokenAmount") or {}).get("uiAmount"))
        return out
    pre, post = amounts("preTokenBalances"), amounts("postTokenBalances")
    return {m: post.get(m, 0.0) - pre.get(m, 0.0) for m in set(pre) | set(post)
            if m not in STABLE_MINTS and abs(post.get(m, 0.0) - pre.get(m, 0.0)) > 0}

async def check_wallet(addr: str, sem: asyncio.Semaphore) -> None:
    async with sem:
        last = WALLET_LAST.get(addr)
        opts: dict = {"limit": 10}
        if last:
            opts["until"] = last
        sigs = await rpc("getSignaturesForAddress", [addr, opts]) or []
        if not sigs:
            return
        WALLET_LAST[addr] = sigs[0]["signature"]
        if not last:  # первый проход: только запоминаем позицию, без алертов по старым сделкам
            return
        for item in reversed(sigs):
            if item.get("err"):
                continue
            try:
                tx = await rpc("getTransaction", [item["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 2}])
            except Exception:
                log.warning("getTransaction failed for %s", item["signature"])
                continue  # одна неудачная транзакция не должна ронять разбор остальных
            if any(uset(u, "DEV_TRACK_LAUNCHES") for u in map(str, recipients())):
                for new_mint in intel2.launched_mints(tx, addr):
                    await launch_alert(addr, new_mint, item["signature"])
            for mint, delta in token_deltas(tx, addr).items():
                await wallet_alert(addr, mint, delta, item["signature"])

def dev_creators() -> set[str]:
    """Создатели открытых сигналов: за ними следим даже если их нет в списке кошельков."""
    return {str(t["trade"].get("creator") or "") for t in list(tracked.values())[-15:]} - {""}

def is_dev_wallet(addr: str, name: str = "") -> bool:
    """Дев-кошелёк: создатель отслеживаемого сигнала, создатель из истории дева или кошелёк с «dev» в названии."""
    if addr in dev_creators() or "dev" in name.lower():
        return True
    try:
        return db.db().execute("SELECT 1 FROM dev_tokens WHERE creator=? LIMIT 1", (addr,)).fetchone() is not None
    except Exception:
        return False

def watch_addresses() -> list[str]:
    ids = list(map(str, recipients()))
    extra = dev_creators() if any(uset(u, "DEV_TRACK_TX") or uset(u, "DEV_TRACK_LAUNCHES") for u in ids) else set()
    lists = [a for u in ids for a in wallets_of(u)]
    return list(dict.fromkeys([*lists, *extra]))

def addr_audience(addr: str, mint: str | None = None) -> list[tuple[str, str]]:
    """Кому интересен адрес: (chat_id, название) — у кого он в списке, и получатели сделок этого создателя."""
    out: dict[str, str] = {str(u): wallets_of(u)[addr] for u in map(str, recipients()) if addr in wallets_of(u)}
    for t in list(tracked.values())[-15:]:
        if t["trade"].get("creator") == addr:
            for u in t["trade"].get("recipients") or [str(i) for i in recipients()]:
                out.setdefault(str(u), addr[:6])
    return list(out.items())

async def launch_alert(addr: str, mint: str, sig: str) -> None:
    """Dev Tracker: дев запустил новый токен. Один алерт на пару (дев, mint)."""
    if not intel2.record_launch(addr, mint, sig):
        return
    try:
        intel.record_dev_token(addr, mint)
    except Exception:
        log.exception("record_dev_token")
    prior = max(0, intel2.dev_launch_count(addr) - 1)
    for uid, name in addr_audience(addr):
        await broadcast(
            f"🚀 <b>Дев {name} запустил новый токен</b>\n"
            f"Запусков этого дева, замеченных ботом ранее: {prior}\n"
            "Токен только создан: данных для оценки может не быть (UNKNOWN), это не «безопасно». Проверь /check.\n"
            f"<a href=\"https://solscan.io/tx/{sig}\">Транзакция</a> | <a href=\"https://dexscreener.com/solana/{mint}\">DexScreener</a> | "
            f"<a href=\"https://pump.fun/coin/{mint}\">pump.fun</a>\n<code>{mint}</code>", to=[uid], flag="DEV_TRACK_LAUNCHES")

async def wallet_alert(addr: str, mint: str, delta: float, sig: str) -> None:
    t = tracked.get(mint)
    dev = bool(t and t["trade"].get("creator") == addr)
    dex = await get_dex_data(mint)
    base = (dex or {}).get("baseToken") or {}
    label = f"{base.get('name', '?')} (${base.get('symbol', '?')})"
    try:
        intel.record_smart_event(addr, mint, delta, number((dex or {}).get("priceUsd")), sig)
    except Exception:
        log.exception("record_smart_event")
    vol = f"{abs(delta):,.0f}" if abs(delta) >= 100 else f"{abs(delta):,.4f}".rstrip("0").rstrip(".")
    links = (f"<a href=\"https://solscan.io/tx/{sig}\">Транзакция</a> | "
             f"<a href=\"{(dex or {}).get('url') or 'https://dexscreener.com/solana/' + mint}\">Пара</a>\n<code>{mint}</code>")
    for uid, name in addr_audience(addr):
        dev_wallet = is_dev_wallet(addr, name)
        if delta > 0 and not dev and not dev_wallet and uset(uid, "COPY_SMART"):
            try:
                await copy_trade(uid, name, mint, dex)
            except Exception:
                log.exception("copy_trade")
        if (dev or dev_wallet) and not uset(uid, "DEV_TRACK_TX"):
            continue  # транзакции девов выключены у этого пользователя
        if not dev and not dev_wallet and not uset(uid, "SMART_TRACK_TX"):
            continue
        if not dev and not dev_wallet:
            _px = number((dex or {}).get("priceUsd"))
            _min = number(uset(uid, "SMART_MIN_USD"))
            if _min > 0 and _px > 0 and abs(delta) * _px < _min:
                continue  # сделка меньше личного порога; без цены порог не применяется
        if dev and delta < 0:
            head = f"🔴 <b>Дев {name} продаёт {label}</b>"
        elif dev_wallet and delta < 0:
            head = f"🛠 <b>Дев {name} продаёт {label}</b>"
        elif dev_wallet:
            head = f"🛠 <b>Дев {name} покупает {label}</b>"
        elif delta < 0:
            head = f"🐋 <b>{name} продаёт {label}</b>"
        else:
            head = f"🐋 <b>{name} покупает {label}</b>"
        body = f"{head}\nОбъём: {vol} токенов\n{links}"
        if delta < 0 and (dev or dev_wallet):
            if dev and uset(uid, "EXIT_ON_DEV_SELL"):
                await emergency_exit(mint, "DEV_SELL", "EXIT_ON_DEV_SELL", f"Дев {name} продаёт токен (транзакция кошелька)")
            await send_alert("DEV_SELL", mint, body, cooldown=0, signal="dev_sell", to=[uid])
        elif delta > 0 and not dev_wallet:
            await send_alert("SMART_BUY", mint, body, cooldown=0, to=[uid])
        else:
            await broadcast(body, to=[uid])

async def wallet_loop() -> None:
    if not SOLANA_RPC_URL:
        log.info("SOLANA_RPC_URL / HELIUS_API_KEY не заданы: алерты кошельков в реальном времени выключены")
        return
    log.info("Реальное время для кошельков включено: %s кошельков каждые %s сек.", len(watch_addresses()), WALLET_POLL_SEC)
    sem = asyncio.Semaphore(4)
    DQ.expect_beat("wallet_loop", WALLET_POLL_SEC * 4 + 300)
    while True:
        started = asyncio.get_event_loop().time()
        results = await asyncio.gather(*(check_wallet(a, sem) for a in watch_addresses()), return_exceptions=True)
        DQ.beat("wallet_loop")
        errors = [r for r in results if isinstance(r, Exception)]
        if errors:
            log.warning("Ошибки опроса кошельков: %s из %s (%s)", len(errors), len(results), errors[0])
        await asyncio.sleep(max(5, WALLET_POLL_SEC - (asyncio.get_event_loop().time() - started)))

def narratives_text() -> str:
    rows = MARKET.get("narratives") or []
    if not rows:
        return "Данных пока нет, сканер ещё не завершил первый проход."
    lines = [f"{i + 1}. <b>{r['word']}</b> — {r['count']} пар, объём 5м ${r['volume']:,.0f}" for i, r in enumerate(rows)]
    return "🧭 <b>Трендовые нарративы (новые пары Solana)</b>\n" + "\n".join(lines) + \
        "\nМонеты с этими словами получают бонус к narrative score."

async def signal_alerts(signal: dict, to: list | None = None) -> None:
    """Advanced Alerts по свежему сигналу: снайперы и признаки угрозы по данным анализа (UNKNOWN не считается угрозой)."""
    mint, a = signal["mint"], signal.get("analysis") or {}
    label = f"{signal['name']} (${signal['symbol']})"
    try:
        sn = a.get("sniper") or {}
        if sn.get("status") in ("WARN", "RISK"):
            await send_alert("SNIPERS", mint, f"🎯 <b>Снайперы: {label}</b> {intel.ICON.get(sn['status'], '')} {sn['status']}\n" +
                             "; ".join(sn.get("notes") or []) + f"\n<code>{mint}</code>", cooldown=0,
                             signal="snipers" if sn["status"] == "RISK" else None, to=to)
        if (a.get("sell") or {}).get("status") == "RISK":
            adv.add_threat(THREAT_FLAGS, mint, "sell_risk", time.time())
        m = signal.get("metrics") or {}
        if m.get("mint_auth") or m.get("freeze_auth"):
            adv.add_threat(THREAT_FLAGS, mint, "authority", time.time())
        await threat_check(mint, to)  # только получателям этого сигнала
    except Exception:
        log.exception("signal_alerts")

async def handle_pool(pool: dict, included: dict) -> None:
    """Разбор одного пула по настройкам каждого получателя; решение (seen) фиксирует inspect_pool."""
    pool_id = pool.get("id")
    _, _, pool_mint = extract_base_token(pool, included)
    if pool_mint and (pool_mint in tracked or intel.already_signaled(pool_mint)):
        # Тот же токен в новом пуле: миграция, а не новый сигнал
        await migration_check(pool_mint)
        seen_pool_ids.add(pool_id)
        return
    # у каждого пользователя свои фильтры: пул разбирается по каждому уникальному набору настроек
    groups: dict[tuple, tuple[dict, list[str]]] = {}
    for uid in map(str, recipients()):
        c = scan_cfg(uid)
        key = (tuple((k, c[k]) for k in FILTER_KEYS), tuple(sorted(c["_W"].items())))
        groups.setdefault(key, (c, []))[1].append(uid)
    signal, sig_to, owner_pass, per_sig = None, [], False, {}
    for c, uids in sorted(groups.values(), key=lambda g: str(OWNER_CHAT_ID) not in g[1]):
        try:
            sg = await inspect_pool(pool, included, c)
        except Exception:
            log.exception("inspect_pool")
            continue
        if sg:
            sig_to += uids
            signal = signal or sg
            owner_pass = owner_pass or str(OWNER_CHAT_ID) in uids
            per_sig.update({u: sg for u in uids})
    if signal and bot and OWNER_CHAT_ID:
        found_at = datetime.now(timezone.utc)
        lv = levels(signal["price"])
        trade = {
            "mint": signal["mint"], "name": signal["name"], "symbol": signal["symbol"],
            "entry": signal["price"], "url": signal["url"], "found_at": found_at.isoformat(),
            "tp": lv["tp"], "sl": lv["sl"], "status": "open", "hits": [], "reasons": reasons(signal),
            "early": signal["early"], "risk": (signal.get("metrics") or {}).get("risk"),
            "creator_balance": signal["creator_balance"], "wallets_in": (per_sig.get(str(OWNER_CHAT_ID)) or {}).get("wallets_in", {}),
            "wallets_in_u": {u: g["wallets_in"] for u, g in per_sig.items() if not is_owner(u)},
            "u": {u: {"hits": [], "closed": None, "tp_pct": list(user_tp(u)),
                      "sl_pct": number(uset(u, "SL_PCT")),
                      "tp1_sell_pct": number(uset(u, "PAPER_TP1_SELL_PCT")),
                      "tp2_sell_pct": number(uset(u, "PAPER_TP2_SELL_PCT"))} for u in sig_to},
            "creator": signal["creator"], "pool": signal["pool"],
            "analysis": {k: v["status"] for k, v in (signal.get("analysis") or {}).items()},
            "analysis_detail": {k: (signal.get("analysis") or {}).get(k) for k in ("gem_score", "anti_rug2")
                                if isinstance((signal.get("analysis") or {}).get(k), dict)},
            "unified": ((signal.get("analysis") or {}).get("unified") or {}).get("data", {}).get("score"),
            "liq": signal["liquidity"], "recipients": sig_to,
        }
        for _m in {scan_cfg(u)["_MODE"] for u in sig_to}:
            _scan_event("SIGNAL", signal["mint"], _m)
        for u in sig_to:
            if uset(u, "PAPER_ENABLED"):
                paper_open(trade, per_sig[u]["price"], per_sig[u]["liquidity"], u)
        try:
            intel.record_dev_token(signal["creator"], signal["mint"])
            intel.migration_baseline(signal["mint"], await get_dex_pairs(signal["mint"]))
        except Exception:
            log.exception("Не удалось записать историю дева / базу миграций")
        TRADES.append(trade)
        if live_active() and owner_pass:
            live_spawn(live_buy(trade))
        tracked[signal["mint"]] = {
            "name": signal["name"], "symbol": signal["symbol"],
            "price": signal["price"], "url": signal["url"], "found_at": found_at,
            "notified": set(), "last": signal["price"], "max_pct": 0.0, "trade": trade,
            "liq": signal["liquidity"],
        }
        save_trades()
        for u in sig_to:
            await broadcast(make_signal(per_sig[u], u), to=[u])
        await signal_alerts(signal, sig_to)
        await send_discovery_cards(signal)
        await paper_flush()


SCAN_CONCURRENCY = int(os.getenv("SCAN_CONCURRENCY", "8"))

async def handle_pools(pools: list[dict], included: dict) -> None:
    """Разбирает пулы параллельно (раньше — по одному, и медленный анализ задерживал остальные)."""
    sem = asyncio.Semaphore(SCAN_CONCURRENCY)
    seen_mints: set[str] = set()
    async def one(pool: dict) -> None:
        async with sem:
            DQ.beat("scan_loop")
            try:
                await handle_pool(pool, included)
            except Exception:
                log.exception("handle_pool")
    batch = []
    for pool in pools:
        pid = pool.get("id")
        if not pid or pid in seen_pool_ids:
            continue
        _, _, mint = extract_base_token(pool, included)
        if mint and mint in seen_mints:
            continue  # два пула одного токена в одной пачке разбираем не одновременно
        if mint:
            seen_mints.add(mint)
        batch.append(one(pool))
    if batch:
        await asyncio.gather(*batch)

async def gecko_scan() -> None:
    """Основной источник: GeckoTerminal new_pools + свежие данные созревших пулов через pools/multi."""
    payload = await get_json(
        GECKO_URL,
        params={"include": "base_token,quote_token,dex", "page": "1"},
    )
    update_market(payload, included_items(payload))
    # Страница new_pools охватывает лишь последние секунды, а пул моложе MIN_AGE_MINUTES отбрасывается:
    # новые пулы копим в PENDING_POOLS и разбираем позже по свежим данным, когда они повзрослеют.
    for pool in payload.get("data", []):
        pid = pool.get("id")
        addr = (pool.get("attributes") or {}).get("address")
        if pid and addr and pid not in seen_pool_ids and pid not in PENDING_POOLS:
            PENDING_POOLS[pid] = (addr, (pool.get("attributes") or {}).get("pool_created_at"))
            _scan_event("PENDING", addr, "all", "QUEUED")
    min_age = scan_cfg(OWNER_CHAT_ID)["MIN_AGE_MINUTES"]
    ready: list[tuple[str, str]] = []
    for pid, (addr, created) in list(PENDING_POOLS.items()):
        age = age_in_minutes(created)
        if pid in seen_pool_ids or (age < 10**8 and age > PENDING_MAX_MINUTES):
            PENDING_POOLS.pop(pid, None)
        elif age >= min_age or age >= 10**8:
            # Missing/invalid creation time must reach the diagnostic filter as AGE_UNKNOWN,
            # not disappear silently as an ancient pool.
            ready.append((pid, addr))
    ready = ready[-PENDING_BATCH * 3:]
    for i in range(0, len(ready), PENDING_BATCH):
        chunk = ready[i:i + PENDING_BATCH]
        fresh = await get_json(
            GECKO_MULTI_URL.format(",".join(a for _, a in chunk)),
            params={"include": "base_token,quote_token,dex"},
        )
        included = included_items(fresh)
        await handle_pools(fresh.get("data", []), included)
        for pool in fresh.get("data", []):
            if pool.get("id") in seen_pool_ids:
                PENDING_POOLS.pop(pool.get("id"), None)
    while len(PENDING_POOLS) > 500:
        PENDING_POOLS.pop(next(iter(PENDING_POOLS)))


def dex_pair_to_pool(pair: dict) -> tuple[dict, dict]:
    """Пара DexScreener -> структура пула GeckoTerminal, которую понимает inspect_pool."""
    base, quote = pair.get("baseToken") or {}, pair.get("quoteToken") or {}
    m5 = (pair.get("txns") or {}).get("m5") or {}
    created = pair.get("pairCreatedAt")
    created_iso = datetime.fromtimestamp(number(created) / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if created else None
    token_id = "solana_" + str(base.get("address", ""))
    pool = {
        "id": "solana_" + str(pair.get("pairAddress", "")),
        "attributes": {
            "address": pair.get("pairAddress"), "name": f"{base.get('symbol', '?')} / {quote.get('symbol', '?')}",
            "pool_created_at": created_iso,
            "reserve_in_usd": number((pair.get("liquidity") or {}).get("usd")),
            "volume_usd": {"m5": number((pair.get("volume") or {}).get("m5"))},
            "transactions": {"m5": {"buys": m5.get("buys", 0), "sells": m5.get("sells", 0)}},
            "fdv_usd": number(pair.get("fdv")), "base_token_price_usd": pair.get("priceUsd"),
        },
        "relationships": {"base_token": {"data": {"id": token_id}}, "dex": {"data": {"id": str(pair.get("dexId", ""))}}},
    }
    return pool, {token_id: {"attributes": {"name": base.get("name", "Unknown"), "symbol": base.get("symbol", "???")}}}

async def fallback_scan() -> None:
    """Запасной источник, когда GeckoTerminal отвечает ошибкой (429): новые токены из Jupiter,
    данные пулов из DexScreener. Дальше всё идёт через тот же handle_pool и те же фильтры."""
    rows = await get_json(JUP_RECENT_URL)
    for row in rows if isinstance(rows, list) else []:
        mint = row.get("id")
        created = row.get("createdAt") or (row.get("firstPool") or {}).get("createdAt")
        if mint and mint not in PENDING_MINTS and mint not in DONE_MINTS:
            PENDING_MINTS[mint] = created
            _scan_event("PENDING", mint, "all", "QUEUED")
    min_age = scan_cfg(OWNER_CHAT_ID)["MIN_AGE_MINUTES"]
    ready: list[str] = []
    for mint, created in list(PENDING_MINTS.items()):
        age = age_in_minutes(created)
        if mint in DONE_MINTS or (age < 10**8 and age > PENDING_MAX_MINUTES):
            PENDING_MINTS.pop(mint, None)
        elif age >= min_age or age >= 10**8:
            ready.append(mint)
    ready = ready[-PENDING_BATCH * 3:]
    mk_pools: list[dict] = []
    mk_inc: dict = {}
    for i in range(0, len(ready), PENDING_BATCH):
        chunk = ready[i:i + PENDING_BATCH]
        pairs = await get_json(DEX_TOKEN_URL + ",".join(chunk))
        best: dict[str, dict] = {}
        for pair in pairs if isinstance(pairs, list) else []:
            addr = (pair.get("baseToken") or {}).get("address")
            if addr in chunk and (addr not in best or number((pair.get("liquidity") or {}).get("usd")) > number((best[addr].get("liquidity") or {}).get("usd"))):
                best[addr] = pair
        todo_pools = []
        for mint, pair in best.items():
            pool, included = dex_pair_to_pool(pair)
            mk_pools.append(pool)
            mk_inc.update(included)
            if pool["id"] in seen_pool_ids:
                DONE_MINTS.add(mint)
                PENDING_MINTS.pop(mint, None)
                continue
            todo_pools.append((mint, pool, included))
        sem = asyncio.Semaphore(SCAN_CONCURRENCY)
        async def one(pool, included):
            async with sem:
                DQ.beat("scan_loop")
                try:
                    await handle_pool(pool, included)
                except Exception:
                    log.exception("handle_pool")
        await asyncio.gather(*(one(p, i) for _, p, i in todo_pools))
        for mint, pool, _ in todo_pools:
            if pool["id"] in seen_pool_ids:
                DONE_MINTS.add(mint)
                PENDING_MINTS.pop(mint, None)
    while len(PENDING_MINTS) > 500:
        PENDING_MINTS.pop(next(iter(PENDING_MINTS)))
    if mk_pools:  # без этого при 429 от GeckoTerminal обзор рынка пустой, а индикатор на Home красный
        update_market({"data": mk_pools}, mk_inc)

async def scan_loop():
    global seen_pool_ids, DONE_MINTS
    fails = 0
    while True:
        DQ.beat("scan_loop")
        if not SCAN_ENABLED:
            await asyncio.sleep(5)
            continue
        started = time.monotonic()
        ok = True
        try:
            try:
                if GECKO_LIMITER.cooldown_remaining() > 0:
                    raise RuntimeError(f"cooldown {GECKO_LIMITER.cooldown_remaining():.0f}s")
                await gecko_scan()
            except Exception as exc:
                log.warning("GeckoTerminal недоступен (%s), запасной источник Jupiter + DexScreener", exc)
                await fallback_scan()
            if len(seen_pool_ids) > 5000:
                seen_pool_ids = set(list(seen_pool_ids)[-2000:])
            if len(DONE_MINTS) > 5000:
                DONE_MINTS = set(list(DONE_MINTS)[-2000:])
        except Exception:
            ok = False
            log.exception("Ошибка цикла сканирования")
        # Обе попытки упали -> пауза растёт (x2, до 120 с), пока ошибка не уйдёт; после успеха — минимальная.
        fails = 0 if ok else fails + 1
        base = max(2, SCAN_INTERVAL)
        delay = min(120.0, base * (2 ** fails)) if fails else max(0.0, base - (time.monotonic() - started))
        if fails:
            log.warning("Сканирование не удалось %d раз подряд, пауза %.0f с", fails, delay)
        await asyncio.sleep(delay)

@dp.message(Command("start"))
async def start(message: Message):
    if not is_allowed(message.chat.id):
        await message.answer(f"Нет доступа. Передай владельцу свой ID: <code>{message.chat.id}</code>", parse_mode="HTML")
        return
    head = _cmd_lang("🛰 <b>Solana Gem Hunter запущен</b>\nЯ ищу новые пары Solana и присылаю монеты, прошедшие фильтры.\n",
                     "🛰 <b>Solana Gem Hunter is running</b>\nI look for new Solana pairs and send coins that pass the filters.\n")
    body = "\n".join(f"/{c} — {_cmd_desc(c, sh, lg)[0].replace('<', '&lt;').replace('>', '&gt;')}" for c, sh, lg in COMMANDS)
    await message.answer(head + "\n" + body, parse_mode="HTML")

@dp.message(Command("app"))
async def app_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    if not WEBAPP_URL.startswith("https://"):
        await message.answer("Задай WEBAPP_URL (https) — публичный адрес сервиса.")
        return
    await message.answer(
        "Панель управления:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="⚙️ Открыть панель", web_app=WebAppInfo(url=WEBAPP_URL))
        ]]),
    )

class TrBot(Bot):
    """Bot, переводящий исходящие тексты и кнопки на выбранный язык (/lang)."""
    async def __call__(self, method, request_timeout=None):
        if i18n.LANG == "en":
            upd = {}
            for f in ("text", "caption", "description"):
                if isinstance(getattr(method, f, None), str):
                    upd[f] = i18n.tr(getattr(method, f))
            mk = getattr(method, "reply_markup", None)
            if isinstance(mk, InlineKeyboardMarkup):
                upd["reply_markup"] = mk.model_copy(update={"inline_keyboard": [
                    [b.model_copy(update={"text": i18n.tr(b.text)}) for b in row] for row in mk.inline_keyboard]})
            cmds = getattr(method, "commands", None)
            if cmds:
                upd["commands"] = [c.model_copy(update={"description": i18n.tr(c.description)}) for c in cmds]
            mb = getattr(method, "menu_button", None)
            if isinstance(mb, MenuButtonWebApp):
                upd["menu_button"] = mb.model_copy(update={"text": i18n.tr(mb.text)})
            if upd:
                method = method.model_copy(update=upd)
        return await super().__call__(method, request_timeout=request_timeout)

async def apply_lang_menu() -> None:
    try:
        await bot.set_my_commands([BotCommand(command=c, description=_cmd_desc(c, s, l)[0][:256]) for c, s, l in COMMANDS])
        if WEBAPP_URL.startswith("https://") and OWNER_CHAT_ID:
            await bot.set_chat_menu_button(chat_id=int(OWNER_CHAT_ID),
                                           menu_button=MenuButtonWebApp(text="Панель", web_app=WebAppInfo(url=WEBAPP_URL)))
    except Exception:
        log.exception("Не удалось обновить меню команд")

@dp.message(Command("lang"))
async def lang_command(message: Message):
    if not is_owner(message.chat.id):
        return
    parts = (message.text or "").split(maxsplit=1)
    arg = parts[1].strip().lower() if len(parts) > 1 else ""
    new = "en" if arg in ("en", "eng", "english") else "ru" if arg in ("ru", "rus", "russian") else ("ru" if i18n.LANG == "en" else "en")
    i18n.set_lang(new)
    await message.answer("Язык: русский (везде: бот и панель)" if new == "ru" else "Language: English (bot and panel)")
    await apply_lang_menu()

@dp.message(Command("wallets"))
async def wallets_command(message: Message):
    """/wallets — сколько кошельков отслеживается; /wallets clear — убрать все (владелец)."""
    if not is_allowed(message.chat.id):
        return
    W = wallets_of(message.chat.id)
    parts = (message.text or "").split()
    if len(parts) > 1 and parts[1].lower() == "clear":
        n = len(W)
        W.clear()
        save_settings()
        await message.answer(f"Удалено кошельков: {n}. Отслеживаемых кошельков: 0")
        return
    await message.answer(f"Отслеживаемых кошельков: {len(W)}. Убрать все: /wallets clear")

@dp.message(Command("status"))
async def status(message: Message):
    if not is_allowed(message.chat.id):
        return
    U = lambda k: uset(message.chat.id, k)
    await message.answer(
        f"Сеть: Solana\n"
        f"Отслеживаемых кошельков: {len(wallets_of(message.chat.id))} ({'реальное время' if SOLANA_RPC_URL else 'снимки раз в 5 мин, нужен RPC для реального времени'})\n"
        f"Ликвидность от: ${U('MIN_LIQUIDITY_USD'):,.0f}\n"
        f"Возраст пары: {U('MIN_AGE_MINUTES')} мин. — {U('MAX_AGE_HOURS')} ч.\n"
        f"Объём 5м от: ${U('MIN_VOLUME_5M_USD'):,.0f}\n"
        f"Сделок 5м от: {U('MIN_TXNS_5M')}\n"
        f"Narrative score от: {U('MIN_NARRATIVE_SCORE')}/100\n"
        f"RugCheck обязателен: {'да' if U('RUGCHECK_REQUIRED') else 'нет'}\n"
        f"Интервал сканирования: {SCAN_INTERVAL} сек."
    )

@dp.message(Command("list"))
async def list_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    mine = {m: t for m, t in tracked.items() if my_trade(t["trade"], message.chat.id)}
    if not mine:
        await message.answer("Пока нет отслеживаемых монет.")
        return
    lines = []
    for mint, t in mine.items():
        pct = (t["last"] / t["price"] - 1) * 100 if t["price"] else 0
        lines.append(f"{t['name']} (${t['symbol']}): {fmt_pct(pct)} (макс {fmt_pct(t['max_pct'])}) "
                     f"<a href=\"{t['url']}\">пара</a>")
    await message.answer("\n".join(lines), parse_mode="HTML", disable_web_page_preview=True)

async def add_watch(mint: str, call: bool = False, uid: Any = None) -> dict:
    W = wl(uid if uid is not None else OWNER_CHAT_ID)
    mint = mint.strip()
    if not 32 <= len(mint) <= 50 or not mint.isalnum():
        raise ValueError("Некорректный mint-адрес")
    dex = await get_dex_data(mint)
    price = number((dex or {}).get("priceUsd"))
    if not dex or not price:
        raise ValueError("Монета не найдена на DexScreener")
    base = dex.get("baseToken") or {}
    W[mint] = {"name": base.get("name", "?"), "symbol": base.get("symbol", "?"), "price0": price,
                   "last": price, "liq": number((dex.get("liquidity") or {}).get("usd")), "url": dex.get("url") or f"https://dexscreener.com/solana/{mint}",
                   "added": datetime.now(timezone.utc).isoformat()}
    W[mint].update(peak=price, peak_at=W[mint]["added"], call=call,
                   mc0=number(dex.get("marketCap")) or number(dex.get("fdv")))
    save_trades()
    return W[mint]

def watch_stats_text(w: dict) -> str:
    """Доходность с момента, когда ссылку прислали, и пик за это время."""
    p0 = number(w.get("price0"))
    last = number(w.get("last")) or p0
    peak = max(number(w.get("peak")), last, p0)
    if not p0:
        return "❔ Нет цены входа (UNKNOWN)"
    try:
        mins = (datetime.now(timezone.utc) - datetime.fromisoformat(w["added"])).total_seconds() / 60
        age = f"{mins / 60:.1f} ч" if mins >= 120 else f"{mins:.0f} мин"
    except Exception:
        age = "?"
    peak_pct = (peak / p0 - 1) * 100
    now_pct = (last / p0 - 1) * 100
    drop = (last / peak - 1) * 100 if peak else 0.0
    return (f"⏱ С момента, как ты прислал ссылку ({age} назад): <b>{fmt_pct(now_pct)}</b>\n"
            f"Цена тогда ${fmt_price(p0)} → сейчас ${fmt_price(last)}\n"
            f"🏔 Пик: {fmt_pct(peak_pct)} (${fmt_price(peak)}), от пика сейчас {fmt_pct(drop)}")

def stats_text(uid: Any = None) -> str:
    st = trade_stats(uid)
    return (f"📊 <b>Статистика сигналов</b>\nВсего: {st['signals']} (открыто {st['open']}, закрыто {st['closed']})\n"
            f"Win Rate: {st['win_rate']}% ({st['wins']}/{st['closed']})\n"
            f"Суммарный PnL: {fmt_pct(st['total_pnl'])}, средний: {fmt_pct(st['avg_pnl'])}\n"
            f"Лучший: {fmt_pct(st['best']) if st['best'] > 0 else 'нет плюсов'}, худший: {fmt_pct(st['worst']) if st['worst'] < 0 else 'нет минусов'}\n"
            "PnL — гипотетический, по цене входа сигнала.")

async def refresh_market_state() -> None:
    """Market Overview 2.0: состояние BULLISH/NEUTRAL/BEARISH по SOL, объёму, потоку покупок и итогам сигналов."""
    now = time.time()
    if now - SOL_CACHE["ts"] > 300:
        SOL_CACHE["ts"] = now
        dex = await get_dex_data(intel.WSOL)
        pc = (dex or {}).get("priceChange") or {}
        SOL_CACHE["h1"] = number(pc["h1"]) if pc.get("h1") is not None else None
        SOL_CACHE["h24"] = number(pc["h24"]) if pc.get("h24") is not None else None
        if MARKET["updated"]:
            MARKET_VOL_HIST.append(MARKET["volume_m5"])
            del MARKET_VOL_HIST[:-12]
    results = [user_view(t, OWNER_CHAT_ID)[1] for t in TRADES[-30:] if my_trade(t, OWNER_CHAT_ID)]
    MARKET["state"] = adv.market_state(
        SOL_CACHE["h1"], SOL_CACHE["h24"], MARKET["volume_m5"] if MARKET["updated"] else None,
        MARKET_VOL_HIST[:-1] if MARKET_VOL_HIST and MARKET_VOL_HIST[-1] == MARKET["volume_m5"] else MARKET_VOL_HIST,
        MARKET["buys"], MARKET["sells"], results)
    st = MARKET["state"]
    if st:
        rg = adv.regime_tags(SOL_CACHE["h1"], SOL_CACHE["h24"], MARKET["avg_liq"] if MARKET["updated"] else None, st["status"],
                             MARKET["volume_m5"] if MARKET["updated"] else None, MARKET_VOL_HIST[:-1])
        st["tags"], st["tag_notes"] = rg["tags"], rg["notes"]

def market_state_text() -> str:
    st = MARKET.get("state")
    if not st:
        return "Состояние рынка: UNKNOWN (ещё нет данных)"
    icon = {"BULLISH": "🟢", "NEUTRAL": "⚪", "BEARISH": "🔴", "UNKNOWN": "❔"}[st["status"]]
    score = f" (индекс {st['score']:+.2f})" if st["score"] is not None else ""
    tags = st.get("tags") or []
    tag_line = ("\n🏷 Режимы: " + ", ".join(tags) + "\n" + "\n".join(f"• {n}" for n in st.get("tag_notes") or [])) if tags else ""
    return (f"{icon} <b>Состояние рынка: {st['status']}</b>{score}\n" + "\n".join(f"• {n}" for n in st["notes"]) + tag_line +
            "\nЭто описание текущей выборки, не прогноз и не гарантия прибыли.")

def market_text() -> str:
    if not MARKET["updated"]:
        return "Данных пока нет, сканер ещё не завершил первый проход."
    def link(r: dict) -> str:
        addr = r.get("mint") or r.get("pool")
        return f"\n   <a href=\"https://dexscreener.com/solana/{r.get('pool') or addr}\">DexScreener</a>" + (
            f" · <code>{r['mint']}</code>" if r.get("mint") else "") if addr else ""
    top = "\n".join(f"{i + 1}. {r['name']} (${r['symbol']}) — объём 5м ${r['volume']:,.0f}{link(r)}" for i, r in enumerate(MARKET["top"]))
    return (f"🌐 <b>Рынок Solana (новые пары)</b>\nПар в выборке: {MARKET['pools']}\n"
            f"Объём за 5 мин: ${MARKET['volume_m5']:,.0f}\nСредняя ликвидность: ${MARKET['avg_liq']:,.0f}\n"
            f"Тренд-слова: {', '.join(MARKET['words']) or 'нет'}\n\n{top}\n\n{market_state_text()}")


@dp.message(Command("scanstats"))
async def scanstats_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    lines = ["<b>Диагностика сканера</b>"]
    for mode in adaptive_ai.MODES:
        lines.append(f"\n<b>{AI_LABEL[mode]}</b>")
        for minutes, label in ((20, "20 минут"), (60, "1 час"), (1440, "24 часа")):
            d = adaptive_ai.diagnostics(db.db(), minutes, mode)
            lines.append(f"<b>{label}</b>: найдено {d['found']}, проверено {d['checked']}, отклонено {d['rejected']}, прошло {d['passed']} ({d['pass_pct']}%), "
                         f"Pending {d['pending']}, сигналов {d['signals']}, нет данных {d['missing_data']}, ошибок API {d['api_errors']}")
            lines.extend(f"• {html.escape(x['reason'])}: {x['count']} ({x['pct']}%)" for x in d['rejected_by_reason'][:6])
    await message.answer("\n".join(lines), parse_mode="HTML")

@dp.message(Command("stats"))
async def stats_command(message: Message):
    if is_allowed(message.chat.id):
        await message.answer(stats_text(message.chat.id), parse_mode="HTML")

@dp.message(Command("market"))
async def market_command(message: Message):
    if is_allowed(message.chat.id):
        await message.answer(market_text(), parse_mode="HTML")

@dp.message(Command("narratives"))
async def narratives_command(message: Message):
    if is_allowed(message.chat.id):
        await message.answer(narratives_text(), parse_mode="HTML")

@dp.message(Command("ainarr"))
async def ainarr_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    if not llm.enabled():
        await message.answer("LLM не настроен: задай CHEAPDEV_API_KEY.")
        return
    try:
        text = await llm.narratives_summary(http, MARKET.get("narratives") or [])
    except llm.LLMError as e:
        await message.answer(f"AI-анализ недоступен: {e}")
        return
    await message.answer("🤖 AI-анализ нарративов\n\n" + text[:3800] + "\n\nЭто не гарантия и не совет.")

@dp.message(Command("watchlist"))
async def watchlist_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    W = wl(message.chat.id)
    if not W:
        await message.answer("Watchlist пуст. /watch &lt;mint&gt;", parse_mode="HTML")
        return
    def line(w: dict) -> str:
        liq = f", ликвидность ${w['liq']:,.0f}" + (f" ({fmt_pct((w['liq'] / w['liq_ref'] - 1) * 100)} к базе)" if w.get("liq_ref") and w.get("liq") else "") if w.get("liq") else ", ликвидность UNKNOWN"
        pk = max(number(w.get("peak")), w["last"], w["price0"])
        return f"{w['name']} (${w['symbol']}): {fmt_pct((w['last'] / w['price0'] - 1) * 100)}, пик {fmt_pct((pk / w['price0'] - 1) * 100)}{liq}"
    await message.answer("⭐ Watchlist 2.0 — алерты при движении цены и ликвидности на "
                         + "/".join(f"{l:g}" for l in watch_levels(message.chat.id)) + "%\n" + "\n".join(line(w) for w in W.values()))

@dp.message(Command("watch"))
async def watch_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    try:
        w = await add_watch(parts[1] if len(parts) > 1 else "", uid=message.chat.id)
        await message.answer(f"⭐ Добавлено: {w['name']} (${w['symbol']}) по ${fmt_price(w['price0'])}")
    except ValueError as exc:
        await message.answer(str(exc))

@dp.message(Command("unwatch"))
async def unwatch_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    wl(message.chat.id).pop(parts[1] if len(parts) > 1 else "", None)
    save_trades()
    await message.answer("Удалено из watchlist.")

@dp.message(Command("backup"))
async def backup_command(message: Message):
    if not is_owner(message.chat.id):
        return
    path = db.backup(os.path.join(DATA_DIR, "backups"))
    db.audit("owner", "backup", os.path.basename(path))
    await message.answer_document(FSInputFile(path), caption="Резервная копия базы (SQLite)")

@dp.message(Command("export"))
async def export_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    await message.answer_document(BufferedInputFile(db.trades_csv(), filename="signals.csv"), caption="История сигналов")

async def backup_loop() -> None:
    while True:
        await asyncio.sleep(24 * 3600)
        try:
            db.backup(os.path.join(DATA_DIR, "backups"))
        except Exception:
            log.exception("Ошибка автоматического бэкапа")

_ANALYSIS_CACHE: dict[str, tuple[float, str]] = {}
_ANALYSIS_LOCKS: dict[str, asyncio.Lock] = {}

async def full_analysis_cached(mint: str) -> str:
    """Один расчёт на токен за 3 минуты: повторные нажатия отвечают сразу."""
    lock = _ANALYSIS_LOCKS.setdefault(mint, asyncio.Lock())
    async with lock:
        hit = _ANALYSIS_CACHE.get(mint)
        if hit and time.time() - hit[0] < 180:
            return hit[1]
        text = await full_analysis(mint, fresh=False)
        _ANALYSIS_CACHE[mint] = (time.time(), text)
        if len(_ANALYSIS_CACHE) > 200:
            _ANALYSIS_CACHE.pop(next(iter(_ANALYSIS_CACHE)), None)
        return text

async def full_analysis(mint: str, fresh: bool = True) -> str:
    pairs = await get_dex_pairs(mint)
    if not pairs:
        return "❔ Токен не найден на DexScreener: данных нет, оценка невозможна (UNKNOWN)."
    dex = max(pairs, key=lambda r: number((r.get("liquidity") or {}).get("usd")))
    pool = dex.get("pairAddress", "")
    attrs = None
    try:
        attrs = ((await get_json(f"{intel.GECKO}/pools/{pool}")).get("data") or {}).get("attributes")
    except Exception:
        pass
    report = await rug_report(mint, fresh=fresh)
    ok_, bad, metrics = anti_rug(report)
    _, holders = await wallet_intel(mint, report)
    a = await run_analysis(mint, pool, report, number(dex.get("priceUsd")), number((dex.get("liquidity") or {}).get("usd")),
                           number(dex.get("fdv")), attrs, holders)
    base = dex.get("baseToken") or {}
    tx5 = (dex.get("txns") or {}).get("m5") or {}
    liq_now = number((dex.get("liquidity") or {}).get("usd"))
    vol5 = number((dex.get("volume") or {}).get("m5"))
    has_age = bool(dex.get("pairCreatedAt"))
    age_m = age_in_minutes_ms(dex.get("pairCreatedAt")) if has_age else 0.0
    n_score, _t = narrative_score(base.get("name", ""), base.get("symbol", ""))
    try:
        a = await extend_analysis(
            a, mint=mint, name=base.get("name", ""), symbol=base.get("symbol", ""), dex=dex, report=report,
            metrics=metrics if report else None, rug_ok=ok_ if report else None,
            early=early_score(age_m, int(number(tx5.get("buys"))), int(number(tx5.get("sells"))), liq_now, vol5) if has_age and tx5 else None,
            narrative=n_score, buys=number(tx5.get("buys")), sells=number(tx5.get("sells")), liquidity=liq_now, volume=vol5,
            created_ms=number(dex.get("pairCreatedAt")))
    except Exception:
        log.exception("extend_analysis")
    mig = len({p.get("pairAddress") for p in pairs})
    return (f"🔬 <b>{base.get('name', '?')} (${base.get('symbol', '?')})</b>\n"
            + ("🛡 Anti-Rug: " + ("проходит фильтры" if ok_ else "не проходит: " + ", ".join(bad)) + "\n" if report else "🛡 Anti-Rug: UNKNOWN (нет отчёта RugCheck)\n")
            + (f"💲 ${fmt_price(number(dex.get('priceUsd')))} | ликвидность ${number((dex.get('liquidity') or {}).get('usd')):,.0f} | "
               f"FDV ${number(dex.get('fdv')):,.0f}\n"
               f"📈 5м {number((dex.get('priceChange') or {}).get('m5')):+.1f}% | 1ч {number((dex.get('priceChange') or {}).get('h1')):+.1f}% | "
               f"24ч {number((dex.get('priceChange') or {}).get('h24')):+.1f}% | объём 24ч ${number((dex.get('volume') or {}).get('h24')):,.0f}\n"
               + (f"🕒 Возраст пары: {format_age(age_in_minutes_ms(dex.get('pairCreatedAt')))}\n" if dex.get("pairCreatedAt") else ""))
            + f"🔀 Пулов у токена: {mig} ({', '.join(sorted({str(p.get('dexId')) for p in pairs}))})\n\n"
            + intel.format_analysis(a, verbose=True)
            + "\n\n⚠️ Оценка по открытым данным. UNKNOWN значит «данных недостаточно», а не «безопасно». Не гарантия безопасности или прибыли."
            + f"\n\n🔗 <a href=\"{dex.get('url') or 'https://dexscreener.com/solana/' + mint}\">DexScreener</a> | "
              f"<a href=\"https://axiom.trade/meme/{pool}\">Axiom</a> | "
              f"<a href=\"https://solscan.io/token/{mint}\">Solscan</a> | "
              f"<a href=\"https://rugcheck.xyz/tokens/{mint}\">RugCheck</a> | "
              f"<a href=\"https://birdeye.so/token/{mint}?chain=solana\">Birdeye</a> | "
              f"<a href=\"https://gmgn.ai/sol/token/{mint}\">GMGN</a>"
            + f"\n<code>{mint}</code>")

def age_in_minutes_ms(created_ms: Any) -> float:
    return max(0.0, (datetime.now(timezone.utc).timestamp() * 1000 - number(created_ms)) / 60000)

def format_age(minutes: float) -> str:
    return f"{minutes:.0f} мин." if minutes < 120 else f"{minutes / 60:.1f} ч." if minutes < 2880 else f"{minutes / 1440:.1f} дн."

BASE58_RE = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")

async def resolve_mint(candidate: str) -> str | None:
    """Адрес из сообщения может быть mint-ом токена или адресом пары (ссылки DexScreener/Birdeye): определяем, что это."""
    if await get_dex_pairs(candidate):
        return candidate
    try:
        data = await get_json(f"https://api.dexscreener.com/latest/dex/pairs/solana/{candidate}")
        pair = ((data or {}).get("pairs") or [None])[0] or {}
        return (pair.get("baseToken") or {}).get("address")
    except Exception:
        return None

def extract_candidates(text: str) -> list[str]:
    out: list[str] = []
    for c in BASE58_RE.findall(text or ""):
        if c not in out and c not in STABLE_MINTS and c != "So11111111111111111111111111111111111111112":
            out.append(c)
    return out[:3]

@dp.message(F.text & ~F.text.startswith("/"))
async def link_analysis(message: Message):
    """Ссылка или адрес токена в чате: бот присылает разбор и ссылки."""
    if not is_allowed(message.chat.id):
        return
    cands = extract_candidates(message.text)
    if not cands:
        return
    wait = await message.answer("🔎 Анализирую…")
    done: set[str] = set()
    for cand in cands:
        try:
            mint = await resolve_mint(cand)
            if not mint:
                continue
            if mint in done:
                continue
            done.add(mint)
            await message.answer(await full_analysis(mint), parse_mode="HTML", disable_web_page_preview=True)
            if is_allowed(message.chat.id):
                try:
                    W = wl(message.chat.id)
                    if mint in W:
                        W[mint]["call"] = True
                        await message.answer("📌 Уже отслеживаю:\n" + watch_stats_text(W[mint]), parse_mode="HTML")
                    else:
                        w = await add_watch(mint, call=True, uid=message.chat.id)
                        await message.answer(f"📌 Начал отслеживать с этого момента: ${fmt_price(w['price0'])}. "
                                             "Пришлю ссылку снова — покажу % и пик. Убрать: /unwatch &lt;mint&gt;", parse_mode="HTML")
                except ValueError as exc:
                    log.info("Не добавлен в watchlist: %s", exc)
        except Exception:
            log.exception("Ошибка анализа ссылки %s", cand)
            await message.answer("❔ Не удалось получить данные по этому адресу (UNKNOWN). Попробуй позже.")
    if not done:
        await message.answer("❔ Не нашёл Solana-токен по этому адресу на DexScreener: данных нет (UNKNOWN).")
    try:
        await wait.delete()
    except Exception:
        pass

def flow_snapshot(mint: str, events: list[dict], keep: int = 30) -> dict:
    """Store a snapshot of observed buyers/sellers and return the inflow dynamics over stored snapshots."""
    import json as _json
    buyers = sorted({e["wallet"] for e in events if e.get("side") == "buy"})
    sellers = sorted({e["wallet"] for e in events if e.get("side") == "sell"})
    with db._lock:
        c = db.db()
        if events:
            c.execute("INSERT INTO flow_snapshots(mint,ts,buyers,sellers,buy_txs,sell_txs) VALUES (?,?,?,?,?,?)",
                      (mint, db.now(), _json.dumps(buyers), _json.dumps(sellers),
                       sum(1 for e in events if e.get("side") == "buy"), sum(1 for e in events if e.get("side") == "sell")))
            c.execute("DELETE FROM flow_snapshots WHERE mint=? AND id NOT IN "
                      "(SELECT id FROM flow_snapshots WHERE mint=? ORDER BY id DESC LIMIT ?)", (mint, mint, keep))
        rows = [dict(r) for r in c.execute("SELECT ts,buyers,sellers FROM flow_snapshots WHERE mint=? ORDER BY id", (mint,))]
    snaps = [{"ts": r["ts"], "buyers": _json.loads(r["buyers"]), "sellers": _json.loads(r["sellers"])} for r in rows]
    return flow.inflow_dynamics(snaps)

FLOW_TRACK_MINUTES = float(os.getenv("FLOW_TRACK_MINUTES", "15") or 0)

async def flow_track_loop() -> None:
    """Periodically snapshots buyers of the owner's open Paper positions (max 3 tokens, 40 txs each) so inflow
    dynamics accumulate without manual /flow calls. FLOW_TRACK_MINUTES=0 turns it off; needs an RPC."""
    if FLOW_TRACK_MINUTES <= 0:
        return
    while True:
        await asyncio.sleep(FLOW_TRACK_MINUTES * 60)
        if not SOLANA_RPC_URL:
            continue
        try:
            mints = [t["mint"] for t in TRADES if isinstance(t.get("paper"), dict) and t["paper"].get("status") == "open"][:3]
            for mint in mints:
                _FLOW_CACHE.pop(mint, None)
                await flow_report(mint, limit=40)
        except Exception:
            log.exception("flow_track_loop")

_FLOW_CACHE: dict[str, tuple[float, str]] = {}

async def flow_report(mint: str, limit: int = 80) -> str:
    """Unique buyers / organic growth / co-buy clusters по недавним транзакциям пула. Нужен RPC."""
    if not SOLANA_RPC_URL:
        return "❔ Нужен RPC (ALCHEMY_API_KEY / HELIUS_API_KEY / SOLANA_RPC_URL): без него покупатели пула не видны (UNKNOWN)."
    hit = _FLOW_CACHE.get(mint)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    pairs = await get_dex_pairs(mint)
    if not pairs:
        return "❔ Токен не найден на DexScreener: данных нет (UNKNOWN)."
    dex = max(pairs, key=lambda r: number((r.get("liquidity") or {}).get("usd")))
    pool = dex.get("pairAddress", "")
    base = dex.get("baseToken") or {}
    events = await flow.fetch_events(rpc, pool, mint, limit=limit)
    res = flow.analyze(events)
    stamp = db.now()
    agg: dict[str, list] = {}
    for e in events:
        a = agg.setdefault(e["wallet"], [0, 0, e["slot"], e["slot"]])
        a[0 if e["side"] == "buy" else 1] += 1
        a[2], a[3] = min(a[2], e["slot"]), max(a[3], e["slot"])
    with db._lock:
        db.db().executemany(
            "INSERT INTO pool_flow_wallets(mint,wallet,buys,sells,first_slot,last_slot,updated_at) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(mint,wallet) DO UPDATE SET buys=excluded.buys, sells=excluded.sells, last_slot=excluded.last_slot, updated_at=excluded.updated_at",
            [(mint, w, v[0], v[1], v[2], v[3], stamp) for w, v in agg.items()])
    dyn = flow_snapshot(mint, events)
    rows = [dict(r) for r in db.db().execute("SELECT mint, wallet, buys FROM pool_flow_wallets WHERE buys>0")]
    co = [c for c in flow.cohorts(rows)["pairs"] if mint in {r["mint"] for r in rows if r["wallet"] in (c["a"], c["b"])}]
    icon = {"UNKNOWN": "❔", "CLEAR": "🟡", "WARN": "🟠", "RISK": "🔴"}[res["status"]]
    lines = [f"🧬 <b>Поток покупателей: {html.escape(str(base.get('name', '?')))} (${html.escape(str(base.get('symbol', '?')))})</b>",
             f"{icon} <b>{res['status']}</b> · транзакций в окне {res['sample_txs']} (покупок {res['buy_txs']}, продаж {res['sell_txs']})",
             f"👥 уникальных покупателей {res['unique_buyers']}, продавцов {res['unique_sellers']}"]
    lines += ["• " + html.escape(n) for n in res["notes"]]
    lines += ["⚠️ " + html.escape(f) for f in res["flags"]]
    tr_icon = {"ACCELERATING": "📈", "STEADY": "➖", "FADING": "📉", "STALLED": "⛔", "UNKNOWN": "❔"}[dyn["trend"]]
    lines.append(f"{tr_icon} <b>Динамика притока: {dyn['trend']}</b> · снимков {dyn['snapshots']} · {html.escape(dyn['note'])}")
    if co:
        lines.append("🔗 Совместные покупки с кошельками из других токенов (корреляция, не доказательство общего владельца):")
        lines += [f"  {c['a'][:6]}…+{c['b'][:6]}… — общих токенов {c['shared_mints']}" for c in co[:3]]
    lines.append("<i>Окно: последние ~80 транзакций пула; не полный список покупателей. Не прогноз.</i>")
    out = "\n".join(lines)
    _FLOW_CACHE[mint] = (time.time(), out)
    return out

@dp.message(Command("flow"))
async def flow_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    mint = parts[1].strip() if len(parts) > 1 else ""
    if not 32 <= len(mint) <= 50 or not mint.isalnum():
        await message.answer("Использование: /flow &lt;mint&gt;", parse_mode="HTML")
        return
    try:
        await message.answer(await flow_report(mint), parse_mode="HTML", disable_web_page_preview=True)
    except Exception:
        log.exception("flow_report")
        await message.answer("Не удалось получить транзакции пула (ошибка RPC). Попробуйте позже.")

async def runner_report(mint: str) -> str:
    """Early Runner Detector: правила по DexScreener + Anti-Rug + (если есть RPC) потоку покупателей. Только аналитика."""
    pairs = await get_dex_pairs(mint)
    if not pairs:
        return "❔ Токен не найден на DexScreener: данных нет (UNKNOWN)."
    dex = max(pairs, key=lambda r: number((r.get("liquidity") or {}).get("usd")))
    report = await rug_report(mint)
    rug_ok = anti_rug(report)[0] if report else None
    flow_res = None
    if SOLANA_RPC_URL and dex.get("pairAddress"):
        try:
            flow_res = flow.analyze(await flow.fetch_events(rpc, dex["pairAddress"], mint, limit=60))
        except Exception:
            log.exception("runner flow")
    smart = None
    if report and WALLETS:
        smart = (await wallet_intel(mint, report))[1]
    dev_res = intel.dev_history(report, mint) if report else None
    st = MARKET.get("state") or {}
    r = runner.detect(dex, rug_ok=rug_ok, flow_result=flow_res, regime_status=st.get("status", "UNKNOWN"),
                      smart_holders=smart, dev_result=dev_res)
    base = dex.get("baseToken") or {}
    icon = {"CANDIDATE": "🟢", "WATCH": "🟡", "NO_SIGNAL": "⚪", "AVOID": "🔴", "UNKNOWN": "❔"}[r["signal"]]
    e = html.escape
    lines = [f"🏃 <b>Early Runner: {e(str(base.get('name', '?')))} (${e(str(base.get('symbol', '?')))})</b>",
             f"{icon} <b>{r['signal']}</b> · уверенность: {r['confidence']} · факторов {r['factors']}"]
    for title, key in (("<b>Причины:</b>", "reasons"), ("<b>Риски:</b>", "risks"), ("<b>Неизвестно:</b>", "unknown")):
        if r[key]:
            lines.append(f"{title}\n" + "\n".join(f"• {e(x)}" for x in r[key]))
    lines.append("<b>Источники:</b> " + e(", ".join(r["sources"])))
    lines.append(e(r["note"]))
    return "\n".join(lines)

@dp.message(Command("runner"))
async def runner_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    mint = parts[1].strip() if len(parts) > 1 else ""
    if not 32 <= len(mint) <= 50 or not mint.isalnum():
        await message.answer("Использование: /runner &lt;mint&gt;", parse_mode="HTML")
        return
    try:
        await message.answer(await runner_report(mint), parse_mode="HTML", disable_web_page_preview=True)
    except Exception:
        log.exception("runner_report")
        await message.answer("Не удалось получить данные для оценки. Попробуйте позже.")

async def entry_report(mint: str) -> str:
    """Entry Optimizer: правила по данным DexScreener + Anti-Rug + режим рынка. Только аналитика."""
    pairs = await get_dex_pairs(mint)
    if not pairs:
        return "❔ Токен не найден на DexScreener: данных нет (UNKNOWN)."
    dex = max(pairs, key=lambda r: number((r.get("liquidity") or {}).get("usd")))
    report = await rug_report(mint)
    rug_ok = anti_rug(report)[0] if report else None
    st = MARKET.get("state") or {}
    r = entry.assess(dex, rug_ok=rug_ok, regime_tags=st.get("tags") or [], regime_status=st.get("status", "UNKNOWN"))
    base = dex.get("baseToken") or {}
    icon = {"FAVORABLE": "🟢", "WAIT": "🟡", "AVOID": "🔴", "UNKNOWN": "❔"}[r["verdict"]]
    e = html.escape
    lines = [f"🎯 <b>Entry: {e(str(base.get('name', '?')))} (${e(str(base.get('symbol', '?')))})</b>",
             f"{icon} <b>{r['verdict']}</b> · риск входа: {r['risk']}"]
    for title, key in (("<b>За:</b>", "pros"), ("<b>Против:</b>", "cons"), ("<b>Неизвестно:</b>", "unknown")):
        if r[key]:
            lines.append(f"{title}\n" + "\n".join(f"• {e(x)}" for x in r[key]))
    if r["zone"]:
        z = r["zone"]
        lines.append(f"<b>Зона:</b> ${z['low']:.8g} – ${z['high']:.8g} ({e(z['basis'])})")
    if r["scenarios"]:
        lines.append("<b>Сценарии:</b>\n" + "\n".join(f"• {e(x)}" for x in r["scenarios"]))
    lines.append(e(r["note"]))
    return "\n".join(lines)

@dp.message(Command("entry"))
async def entry_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    mint = parts[1].strip() if len(parts) > 1 else ""
    if not 32 <= len(mint) <= 50 or not mint.isalnum():
        await message.answer("Использование: /entry &lt;mint&gt;", parse_mode="HTML")
        return
    try:
        await message.answer(await entry_report(mint), parse_mode="HTML", disable_web_page_preview=True)
    except Exception:
        log.exception("entry_report")
        await message.answer("Не удалось получить данные для оценки входа. Попробуйте позже.")

_BACKTEST_LOCK = asyncio.Lock()

def backtest_cfg(uid: Any) -> dict:
    return {"tp1_pct": uset(uid, "TP1_PCT"), "tp2_pct": uset(uid, "TP2_PCT"), "tp3_pct": uset(uid, "TP3_PCT"),
            "sl_pct": uset(uid, "SL_PCT"), "tp1_sell_pct": uset(uid, "PAPER_TP1_SELL_PCT"),
            "tp2_sell_pct": uset(uid, "PAPER_TP2_SELL_PCT"), "size_usd": uset(uid, "PAPER_POSITION_USD"),
            "fee_pct": uset(uid, "PAPER_FEE_PCT"), "slip_pct": uset(uid, "PAPER_SLIPPAGE_PCT"), "max_hold_candles": 288}

async def gather_candles(uid: Any, n: int, tf: int = 5, hold: int = 288) -> tuple[list[tuple[dict, list]], dict, int]:
    """Сигналы пользователя с адресом пула + свечи после сигнала. Возвращает (пары, пропуски, всего сигналов)."""
    picked = [t for t in reversed(TRADES) if my_trade(t, uid) and t.get("pool") and t.get("found_at") and t.get("entry")][:n]
    items, skipped = [], {}
    def skip(why: str) -> None:
        skipped[why] = skipped.get(why, 0) + 1
    for t in picked:
        try:
            since = int(datetime.fromisoformat(t["found_at"]).timestamp())
        except ValueError:
            skip("плохая дата сигнала"); continue
        until = min(int(time.time()), since + hold * tf * 60)
        cs = await candles.load(get_json, t["pool"], since, until, tf)
        if not cs:
            skip("нет свечей"); continue
        if cs[0]["ts"] - since > 2 * tf * 60:
            skip("свечи начинаются позже сигнала"); continue
        items.append((t, cs))
    return items, skipped, len(picked)

def simulate_items(items: list[tuple[dict, list]], cfg: dict, skipped: dict) -> list[dict | None]:
    out = []
    for t, cs in items:
        r = backtest.simulate(float(t["entry"]), cs, {**cfg, "liquidity": float(t.get("liq") or 0)})
        if r:
            r["symbol"] = t.get("symbol")
        else:
            skipped["нет данных для симуляции"] = skipped.get("нет данных для симуляции", 0) + 1
        out.append(r)
    return out

async def run_backtest(uid: Any, n: int = 15, tf: int = 5) -> dict:
    """Повтор сохранённых сигналов на реальных свечах с текущими TP/SL/комиссиями пользователя."""
    cfg = backtest_cfg(uid)
    items, skipped, total = await gather_candles(uid, n, tf, cfg["max_hold_candles"])
    results = simulate_items(items, cfg, skipped)
    return {"summary": backtest.summarize([r for r in results if r], skipped), "total_signals": total, "cfg": cfg}

AB_LIMITS = {"tp1": (1, 100000), "tp2": (1, 100000), "tp3": (1, 100000), "sl": (1, 99), "tp1s": (0, 100), "tp2s": (0, 100), "hold": (1, 288)}

def parse_ab(args: list[str]) -> tuple[dict, int]:
    """/ab tp1=40 tp2=80 tp3=150 sl=20 tp1s=50 tp2s=30 hold=144 n=20 -> (override cfg, n). ValueError on bad input."""
    keymap = {"tp1": "tp1_pct", "tp2": "tp2_pct", "tp3": "tp3_pct", "sl": "sl_pct", "tp1s": "tp1_sell_pct", "tp2s": "tp2_sell_pct", "hold": "max_hold_candles"}
    over, n = {}, 15
    for a in args:
        k, _, v = a.partition("=")
        k = k.lower()
        try:
            val = float(v)
        except ValueError:
            raise ValueError(f"{a}: ожидается ключ=число")
        if k == "n":
            n = int(max(1, min(40, val)))
        elif k in keymap:
            lo, hi = AB_LIMITS[k]
            if not lo <= val <= hi:
                raise ValueError(f"{k}: допустимо от {lo:g} до {hi:g}")
            over[keymap[k]] = int(val) if k == "hold" else val
        else:
            raise ValueError(f"неизвестный параметр {k}")
    if not over:
        raise ValueError("не задано ни одного параметра варианта B")
    return over, n

async def run_ab(uid: Any, over: dict, n: int = 15, tf: int = 5) -> dict:
    cfg_a = backtest_cfg(uid)
    cfg_b = {**cfg_a, **over}
    hold = max(cfg_a["max_hold_candles"], cfg_b["max_hold_candles"])
    items, skipped, total = await gather_candles(uid, n, tf, hold)
    ra, rb = simulate_items(items, cfg_a, skipped), simulate_items(items, cfg_b, {})
    return {"cmp": backtest.compare(list(zip(ra, rb))), "a": backtest.summarize([r for r in ra if r]),
            "b": backtest.summarize([r for r in rb if r]), "cfg_a": cfg_a, "cfg_b": cfg_b, "skipped": skipped, "total_signals": total}

def ab_text(r: dict) -> str:
    c = r["cmp"]
    if not c["n"]:
        why = "; ".join(f"{k}: {v}" for k, v in r["skipped"].items()) or "нет сигналов с адресом пула"
        return f"❔ A/B: нет данных для расчёта ({html.escape(why)})."
    head = {"INSUFFICIENT": f"мало данных: {c['n']} из нужных {c['min_sample']}, вердикта нет",
            "NO_CLEAR_DIFFERENCE": "явной разницы нет", "B_BETTER": "B лучше A (устойчиво на этой выборке)",
            "A_BETTER": "A лучше B (устойчиво на этой выборке)"}[c["verdict"]]
    fmt = lambda x: f"TP {x['tp1_pct']:g}/{x['tp2_pct']:g}/{x['tp3_pct']:g}%, SL {x['sl_pct']:g}%, доли {x['tp1_sell_pct']:g}/{x['tp2_sell_pct']:g}%, удержание до {x['max_hold_candles']} свечей"
    lines = [f"⚖️ <b>A/B на тех же свечах</b>: {head}",
             f"A (текущие): {fmt(r['cfg_a'])}", f"B (вариант): {fmt(r['cfg_b'])}",
             f"Сигналов {c['n']} из {r['total_signals']}",
             f"Средний результат: A {c['avg_a']:+.1f}%, B {c['avg_b']:+.1f}%, разница {c['avg_diff']:+.1f} п.п.",
             f"Итого: A ${c['total_a']:+,.2f}, B ${c['total_b']:+,.2f}",
             f"Лучше B в {c['b_better']}, лучше A в {c['a_better']}, одинаково в {c['same']}"]
    if r["skipped"]:
        lines.append("Пропущено: " + html.escape("; ".join(f"{k} {v}" for k, v in r["skipped"].items())))
    lines.append("Подбор параметров на прошлых данных легко переобучить: проверяй вариант B в Paper на новых сигналах. Не прогноз.")
    return "\n".join(lines)

@dp.message(Command("ab"))
async def ab_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    try:
        over, n = parse_ab((message.text or "").split()[1:])
    except ValueError as exc:
        await message.answer(f"{html.escape(str(exc))}\nИспользование: /ab tp1=40 tp2=80 tp3=150 sl=20 [tp1s=50 tp2s=30 hold=144 n=20]\n"
                             "Вариант B = ваши текущие настройки с указанными изменениями; A = текущие.", parse_mode="HTML")
        return
    if _BACKTEST_LOCK.locked():
        await message.answer("Бэктест уже считается, подождите.")
        return
    async with _BACKTEST_LOCK:
        await message.answer(f"Сравниваю текущие настройки и вариант на последних до {n} сигналах. Это может занять несколько минут.")
        try:
            res = await run_ab(message.chat.id, over, n)
        except Exception:
            log.exception("ab")
            await message.answer("Не удалось посчитать A/B. Попробуйте позже.")
            return
    await message.answer(ab_text(res), parse_mode="HTML")

def exp_store(uid: Any) -> dict:
    return db.kv_get(f"experiments:{uid}", {}) or {}

def exp_save(uid: Any, store: dict) -> None:
    db.kv_set(f"experiments:{uid}", store)

EXP_USAGE = ("/exp new <имя> tp1=40 sl=20 [n=20] — сохранить вариант B\n/exp list — список и последние результаты\n"
             "/exp run <имя> — сравнить на тех же сигналах и свечах\n/exp del <имя>\n"
             "Эксперимент не меняет ваши настройки.")

def exp_list_text(store: dict) -> str:
    if not store:
        return "Экспериментов нет.\n" + EXP_USAGE
    lines = ["🧫 <b>Эксперименты</b>"]
    for name, e in store.items():
        over = ", ".join(f"{k}={v:g}" for k, v in e["over"].items())
        last = e["runs"][-1] if e["runs"] else None
        res = (f"{last['verdict']}, n={last['n']}, B−A {last['avg_diff']:+.1f} п.п." if last and last.get("avg_diff") is not None
               else (last["verdict"] if last else "не запускался"))
        lines.append(f"• <b>{html.escape(name)}</b>: {html.escape(over)} → {html.escape(res)}")
    return "\n".join(lines)

@dp.message(Command("exp"))
async def exp_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    uid = message.chat.id
    parts = (message.text or "").split()[1:]
    sub = parts[0].lower() if parts else "list"
    store = exp_store(uid)
    if sub == "list":
        await message.answer(exp_list_text(store), parse_mode="HTML")
    elif sub == "new" and len(parts) >= 3:
        try:
            over, n = parse_ab(parts[2:])
            experiments.create(store, parts[1], over, n)
        except ValueError as exc:
            await message.answer(html.escape(str(exc)) + "\n" + EXP_USAGE)
            return
        exp_save(uid, store)
        await message.answer(f"Эксперимент {html.escape(parts[1])} сохранён. Запуск: /exp run {html.escape(parts[1])}", parse_mode="HTML")
    elif sub == "del" and len(parts) == 2:
        ok = experiments.delete(store, parts[1])
        exp_save(uid, store)
        await message.answer("Удалён." if ok else "Такого эксперимента нет.")
    elif sub == "run" and len(parts) == 2:
        e = store.get(parts[1])
        if not e:
            await message.answer("Такого эксперимента нет.")
            return
        if _BACKTEST_LOCK.locked():
            await message.answer("Бэктест уже считается, подождите.")
            return
        async with _BACKTEST_LOCK:
            await message.answer("Считаю на тех же сигналах и свечах, это может занять несколько минут.")
            try:
                res = await run_ab(uid, e["over"], e["n"])
            except Exception:
                log.exception("exp run")
                await message.answer("Не удалось посчитать. Попробуйте позже.")
                return
        experiments.record_run(store, parts[1], res)
        exp_save(uid, store)
        await message.answer(ab_text(res), parse_mode="HTML")
    else:
        await message.answer(EXP_USAGE)
async def run_advise(uid: Any, n: int = 40, tf: int = 5) -> dict:
    """Проверка вариантов TP/SL на реальных свечах с отложенной (новой) частью выборки. Настройки не меняет."""
    cfg = backtest_cfg(uid)
    items, skipped, total = await gather_candles(uid, n, tf, cfg["max_hold_candles"])
    chron = [(float(t["entry"]), float(t.get("liq") or 0), cs) for t, cs in reversed(items)]
    res = advisor.verify(chron, cfg)
    return {**res, "total_signals": total, "skipped": skipped, "cfg": cfg}

def advise_text(r: dict) -> str:
    if r["status"] == "INSUFFICIENT":
        return f"❔ Parameter Advisor: {html.escape(r['note'])}"
    lines = [f"🧭 <b>Parameter Advisor</b>: {'есть подтверждённый вариант' if r['status'] == 'CONFIRMED' else 'подтверждённых изменений нет'}",
             f"Сигналов со свечами: {r['n']} из {r['total_signals']}"]
    for x in r["results"]:
        icon = {"CONFIRMED": "✅", "FAILED_HOLDOUT": "⚠️", "NOT_BETTER": "▫️"}[x["status"]]
        hd = f"{x['holdout_diff']:+.1f}" if x["holdout_diff"] is not None else "?"
        lines.append(f"{icon} {html.escape(x['label'])}: выборка B−A {x['train_diff']:+.1f} п.п., на новых {hd} п.п. (n={x['holdout_n']})")
    lines.append("✅ только если лучше и на старой части, и на новой. ⚠️ лучше на старой, но не подтвердилось на новой.")
    lines.append(html.escape(r["note"]))
    return "\n".join(lines)

@dp.message(Command("advise"))
async def advise_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    if _BACKTEST_LOCK.locked():
        await message.answer("Бэктест уже считается, подождите.")
        return
    async with _BACKTEST_LOCK:
        await message.answer("Проверяю варианты TP/SL на свечах последних до 40 сигналов, это может занять несколько минут.")
        try:
            res = await run_advise(message.chat.id)
        except Exception:
            log.exception("advise")
            await message.answer("Не удалось посчитать. Попробуйте позже.")
            return
    await message.answer(advise_text(res), parse_mode="HTML")

def backtest_text(r: dict) -> str:
    sm = r["summary"]
    if not sm["n"]:
        why = "; ".join(f"{k}: {v}" for k, v in sm["skipped"].items()) or "нет сигналов с адресом пула"
        return f"❔ Бэктест: нет данных для расчёта ({html.escape(why)})."
    head = {"INSUFFICIENT": f"мало данных: {sm['n']} из нужных {sm['min_sample']}, вердикта нет",
            "POSITIVE": "в плюсе на выборке", "NEGATIVE": "в минусе на выборке"}[sm["verdict"]]
    cfg = r["cfg"]
    lines = [f"🧪 <b>Бэктест на свечах 5м</b>: {head}",
             f"Сигналов {sm['n']} из {r['total_signals']}; TP {cfg['tp1_pct']:g}/{cfg['tp2_pct']:g}/{cfg['tp3_pct']:g}%, SL {cfg['sl_pct']:g}%, "
             f"позиция ${cfg['size_usd']:g}, комиссия {cfg['fee_pct']:g}%, проскальзывание {cfg['slip_pct']:g}%",
             f"Win rate {sm['win_rate']}%, средний {sm['avg_pct']:+.1f}%, медиана {sm['median_pct']:+.1f}%, итого ${sm['total_usd']:+,.2f}",
             f"Лучший {sm['best_pct']:+.1f}%, худший {sm['worst_pct']:+.1f}%, макс. просадка ${sm['max_drawdown_usd']:,.2f}"
             + (f", profit factor {sm['profit_factor']}" if sm["profit_factor"] is not None else ""),
             "Выходы: " + ", ".join(f"{k} {v}" for k, v in sm["exits"].items())]
    if sm["skipped"]:
        lines.append("Пропущено: " + html.escape("; ".join(f"{k} {v}" for k, v in sm["skipped"].items())))
    lines.append("При касании стопа и цели в одной свече берётся стоп. Это повтор прошлого, не прогноз; MEV и отказы транзакций не учтены.")
    return "\n".join(lines)

@dp.message(Command("backtest"))
async def backtest_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    try:
        n = max(1, min(40, int(parts[1]))) if len(parts) > 1 else 15
    except ValueError:
        await message.answer("Использование: /backtest [число сигналов 1-40]")
        return
    if _BACKTEST_LOCK.locked():
        await message.answer("Бэктест уже считается, подождите.")
        return
    async with _BACKTEST_LOCK:
        await message.answer(f"Считаю на свечах последние до {n} сигналов. Источник ограничивает частоту запросов, это может занять несколько минут.")
        try:
            res = await run_backtest(message.chat.id, n)
        except Exception:
            log.exception("backtest")
            await message.answer("Не удалось посчитать бэктест. Попробуйте позже.")
            return
    await message.answer(backtest_text(res), parse_mode="HTML")

@dp.message(Command("check"))
async def check_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    mint = parts[1].strip() if len(parts) > 1 else ""
    if not 32 <= len(mint) <= 50 or not mint.isalnum():
        await message.answer("Использование: /check &lt;mint&gt;", parse_mode="HTML")
        return
    await message.answer(await full_analysis(mint), parse_mode="HTML", disable_web_page_preview=True)

# --- /pnl: картинка и иксы с момента колла ---
PNL_IMAGES_DIR = os.getenv("PNL_IMAGES_DIR", "pnl_images")
PNL_PINTEREST = [u.strip() for u in os.getenv("PNL_PINTEREST", "").split(",") if u.strip()]
_BROWSER_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}

async def _pinterest_image(url: str) -> bytes | None:
    """Пин (pinterest.com/pin/<id>) -> og:image. Для страницы доски берём случайный пин из её HTML, если он там есть."""
    import random
    async def fetch(u: str) -> str:
        async with http.get(u, headers=_BROWSER_UA, timeout=aiohttp.ClientTimeout(total=15)) as r:
            return await r.text() if r.status == 200 else ""
    html = await fetch(url)
    if "/pin/" not in url:
        ids = sorted(set(re.findall(r"/pin/(\d+)", html)))
        if not ids:
            return None
        html = await fetch(f"https://www.pinterest.com/pin/{random.choice(ids)}/")
    m = re.search(r'<meta[^>]+content="(https://i\.pinimg\.com/[^"]+)"[^>]+og:image"', html) or \
        re.search(r'og:image"[^>]+content="(https://i\.pinimg\.com/[^"]+)"', html)
    if not m:
        return None
    async with http.get(m.group(1), headers=_BROWSER_UA, timeout=aiohttp.ClientTimeout(total=20)) as r:
        return await r.read() if r.status == 200 else None

PNL_CATEGORIES = [(100, "0-99"), (200, "100-199"), (500, "200-499"), (1000, "500-999"), (float("inf"), "1000+")]

PNL_EDITIONS = ("Red Edition", "Classic", "Premium", "Legendary", "Mythic", "Godlike")

def pnl_user_settings(uid: Any) -> dict:
    all_settings = db.kv_get("pnl_user_settings") or {}
    return {"edition": "Classic", "auto_send": False, **(all_settings.get(str(uid)) or {})}

def pnl_save_user_settings(uid: Any, **updates) -> dict:
    all_settings = db.kv_get("pnl_user_settings") or {}
    current = pnl_user_settings(uid)
    current.update(updates)
    if current.get("edition") not in PNL_EDITIONS:
        current["edition"] = "Classic"
    all_settings[str(uid)] = current
    db.kv_set("pnl_user_settings", all_settings)
    return current

def pnl_settings_keyboard(uid: Any) -> InlineKeyboardMarkup:
    cfg = pnl_user_settings(uid)
    rows = [[InlineKeyboardButton(text=("✓ " if cfg["edition"] == name else "") + name, callback_data="pnlcfg:edition:" + str(i))
             for i, name in enumerate(PNL_EDITIONS[:3])],
            [InlineKeyboardButton(text=("✓ " if cfg["edition"] == name else "") + name, callback_data="pnlcfg:edition:" + str(i))
             for i, name in enumerate(PNL_EDITIONS[3:], start=3)],
            [InlineKeyboardButton(text="Автоотправка: " + ("ВКЛ" if cfg["auto_send"] else "ВЫКЛ"), callback_data="pnlcfg:auto:toggle")]]
    return InlineKeyboardMarkup(inline_keyboard=rows)

def pnl_category(pct: float) -> str:
    """Категория карточки по текущему PnL в %: 0-99 (в т.ч. минус), 100-199, 200-499, 500-999, 1000+."""
    return next(name for top, name in PNL_CATEGORIES if pct < top)

async def pnl_random_image(cat: str = "") -> bytes | None:
    """Карточка из категории: папка pnl_images/<cat>/ и PNL_PINTEREST_<CAT> (напр. PNL_PINTEREST_100_199).
    Если в категории пусто, берём общий пул (pnl_images/*, PNL_PINTEREST)."""
    import random
    exts = (".jpg", ".jpeg", ".png", ".webp")
    def files(d: str) -> list:
        try:
            return [("file", os.path.join(d, f)) for f in os.listdir(d) if f.lower().endswith(exts)]
        except OSError:
            return []
    pool: list = []
    if cat:
        key = "PNL_PINTEREST_" + cat.replace("+", "").replace("-", "_")
        pool = [("pin", u.strip()) for u in os.getenv(key, "").split(",") if u.strip()]
        pool += files(os.path.join(PNL_IMAGES_DIR, cat))
    if not pool:
        pool = [("pin", u) for u in PNL_PINTEREST] + files(PNL_IMAGES_DIR)
    random.shuffle(pool)
    for kind, ref in pool[:4]:
        try:
            if kind == "file":
                with open(ref, "rb") as f:
                    return f.read()
            img = await _pinterest_image(ref)
            if img:
                return img
        except Exception as exc:
            log.warning("PnL картинка %s недоступна: %s", ref, exc)
    return None

def fmt_pct_x(x: float) -> str:
    """Множитель цены -> процент к цене колла: 3.5 -> +250%, 0.88 -> -12%."""
    p = (x - 1) * 100
    return f"{p:+,.0f}%" if abs(p) >= 10 else f"{p:+.1f}%"

def fmt_usd_short(v: float) -> str:
    return f"${v / 1e6:.1f}M" if v >= 1e6 else f"${v / 1e3:.1f}K" if v >= 1e3 else f"${v:.0f}"

def pnl_record(mint: str, uid: Any) -> dict | None:
    """Колл по токену: из watchlist (ссылка в чате) или из сигналов бота."""
    w = wl(uid).get(mint) or wl(OWNER_CHAT_ID).get(mint)
    if w and number(w.get("price0")):
        return {"name": w["name"], "symbol": w["symbol"], "p0": number(w["price0"]), "peak": number(w.get("peak")),
                "at": w.get("added"), "mc0": number(w.get("mc0")), "ref": w}
    for t in reversed(TRADES):
        if t.get("mint") == mint and number(t.get("entry")):
            p0 = number(t["entry"])
            return {"name": t["name"], "symbol": t["symbol"], "p0": p0, "peak": p0 * (1 + number(t.get("max_pct")) / 100),
                    "at": t.get("found_at"), "mc0": 0.0, "ref": t}
    return None

async def pnl_mint(message: Message) -> str | None:
    parts = (message.text or "").split()
    texts = [parts[1]] if len(parts) > 1 else []
    r = message.reply_to_message
    if r:
        texts.append(r.text or r.caption or "")
        texts += [e.url for e in (r.entities or r.caption_entities or []) if getattr(e, "url", None)]
    for text in texts:
        for cand in extract_candidates(text):
            mint = await resolve_mint(cand)
            if mint:
                return mint
    if not r:  # без ответа: последний колл
        calls = [(m, w) for m, w in wl(message.chat.id).items() if w.get("call")]
        if calls:
            return max(calls, key=lambda mw: mw[1].get("added") or "")[0]
    return None

def pnl_art_path(cat: str) -> str | None:
    """Выбирает оригинальный мем-арт для PnL; персонажи распределяются по результату в pnl_card."""
    import random
    art_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pnl_meme_art")
    try:
        pool = [os.path.join(art_dir, f) for f in os.listdir(art_dir)
                if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
    except OSError:
        pool = []
    return random.choice(pool) if pool else None

def _age_text(at: str | None) -> str:
    try:
        secs = (datetime.now(timezone.utc) - datetime.fromisoformat(at)).total_seconds()
    except Exception:
        return ""
    return f"{int(secs // 86400)}d {int(secs % 86400 // 3600)}h" if secs >= 86400 else \
           f"{int(secs // 3600)}h {int(secs % 3600 // 60)}m" if secs >= 3600 else f"{int(secs // 60)}m {int(secs % 60)}s"

def pnl_cards_list(uid: Any) -> list[dict]:
    """Источники PNL-карточек: коллы пользователя из избранного, сигналы бота и закрытые Paper-позиции. Цифры из сохранённых данных."""
    out: list[dict] = []
    seen: set = set()
    for mint, w in wl(uid).items():
        p0 = number(w.get("price0"))
        if p0:
            peak = max(number(w.get("peak")), p0)
            last = number(w.get("last")) or p0
            out.append({"kind": "call", "mint": mint, "name": w.get("name"), "symbol": w.get("symbol"), "peak_pct": round((peak / p0 - 1) * 100, 1),
                        "now_pct": round((last / p0 - 1) * 100, 1), "at": w.get("added")})
            seen.add(mint)
    for t in reversed(TRADES[-200:]):
        m, e = t.get("mint"), number(t.get("entry"))
        if m and e and m not in seen and len(out) < 60:
            seen.add(m)
            peak_pct = number(t.get("max_pct"))
            last = number(t.get("last")) or e
            out.append({"kind": "call", "mint": m, "name": t.get("name"), "symbol": t.get("symbol"), "peak_pct": round(max(peak_pct, (last / e - 1) * 100), 1),
                        "now_pct": round((last / e - 1) * 100, 1), "at": t.get("found_at")})
    for t in TRADES:
        pos = paper_pos(t, uid)
        if pos and pos.get("status") == "closed" and t.get("mint"):
            out.append({"kind": "paper", "mint": t["mint"], "name": t.get("name"), "symbol": t.get("symbol"), "peak_pct": None,
                        "now_pct": number(pos.get("pnl_pct")), "pnl_usd": number(pos.get("pnl_usd")), "at": pos.get("opened"), "closed": pos.get("closed")})
    return out[:120]

_PNL_CARD_LAST: dict[str, float] = {}

async def api_pnl_cards(request: web.Request) -> web.Response:
    """GET /api/pnl/cards: список источников. GET /api/pnl/card?mint=&kind=call|paper: JPEG-карточка с фактическими числами."""
    uid = request.get("uid")
    return web.json_response({"cards": pnl_cards_list(uid), "note": "Колл считается от цены добавления; Paper — чистый результат закрытой позиции с комиссиями и проскальзыванием."})

async def api_pnl_card(request: web.Request) -> web.Response:
    uid = request.get("uid")
    mint = str(request.query.get("mint", "")).strip()
    kind = str(request.query.get("kind", "call"))
    if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", mint) or kind not in ("call", "paper"):
        return web.json_response({"error": "Некорректный запрос"}, status=400)
    now = time.time()
    if now - _PNL_CARD_LAST.get(str(uid), 0) < 1.5:
        return web.json_response({"error": "Слишком часто, подожди секунду"}, status=429)
    _PNL_CARD_LAST[str(uid)] = now
    import pnl_card
    if kind == "paper":
        pos = next((paper_pos(t, uid) for t in TRADES if t.get("mint") == mint and (paper_pos(t, uid) or {}).get("status") == "closed"), None)
        t = next((t for t in TRADES if t.get("mint") == mint), {})
        if not pos:
            return web.json_response({"error": "Закрытой Paper-позиции по этому токену нет"}, status=404)
        pct = number(pos.get("pnl_pct"))
        fills = pos.get("fills") or []
        entry_fill = next((f for f in fills if f.get("kind") == "BUY"), {})
        exit_fill = next((f for f in reversed(fills) if f.get("kind") != "BUY"), {})
        img = await asyncio.to_thread(
            pnl_card.render_trade_card,
            t.get("name") or "", t.get("symbol") or "", pct,
            number(pos.get("pnl_usd")), number(pos.get("size")),
            number(entry_fill.get("eff") or pos.get("entry_eff")),
            number(exit_fill.get("eff") or 0), _age_text(pos.get("opened")),
            str(pos.get("trade_id") or "LEGACY"),
            pnl_user_settings(uid).get("edition", "Classic"), mint, fills)
    else:
        rec = pnl_record(mint, uid)
        if not rec:
            return web.json_response({"error": "Колл по токену не найден"}, status=404)
        price = await current_price(mint)
        last = price or rec["p0"]
        peak = max(rec["peak"], last, rec["p0"])
        peak_pct, pct = (peak / rec["p0"] - 1) * 100, (last / rec["p0"] - 1) * 100
        img = await asyncio.to_thread(pnl_card.render, rec["name"], rec["symbol"], peak_pct, pnl_category(peak_pct),
                                      f"Called at {fmt_usd_short(rec['mc0'])}" if rec["mc0"] else "", _age_text(rec["at"]), None, pct)
    return web.Response(body=img, content_type="image/jpeg", headers={"Cache-Control": "no-store"})

@dp.message(Command("pnl"))
async def pnl_command(message: Message):
    uid = message.chat.id
    if not (is_allowed(uid) or (message.from_user and is_allowed(message.from_user.id))):
        return
    mint = await pnl_mint(message)
    if not mint:
        await message.answer("Ответь /pnl на сообщение с токеном (адрес или ссылка) или напиши /pnl &lt;mint&gt;.", parse_mode="HTML")
        return
    rec = pnl_record(mint, uid)
    if not rec:
        await message.answer("Не помню колл по этому токену. Пришли ссылку или адрес в чат, и я начну считать с этого момента.")
        return
    price = await current_price(mint)
    last = price or rec["p0"]
    peak = max(rec["peak"], last, rec["p0"])
    # Максимум только растёт: сохраняем пик, найденный этим запросом, чтобы следующий /pnl не показал меньше
    ref = rec.get("ref")
    if isinstance(ref, dict) and peak > rec["peak"]:
        if "price0" in ref:
            ref["peak"], ref["peak_at"] = peak, datetime.now(timezone.utc).isoformat()
        else:
            ref["max_pct"] = round((peak / rec["p0"] - 1) * 100, 1)
            if ref.get("mint") in tracked:
                tracked[ref["mint"]]["max_pct"] = max(tracked[ref["mint"]].get("max_pct", 0), ref["max_pct"])
        save_trades()
    try:
        secs = (datetime.now(timezone.utc) - datetime.fromisoformat(rec["at"])).total_seconds()
        age = f"{int(secs // 86400)}d {int(secs % 86400 // 3600)}h" if secs >= 86400 else \
              f"{int(secs // 3600)}h {int(secs % 3600 // 60)}m" if secs >= 3600 else f"{int(secs // 60)}m {int(secs % 60)}s"
    except Exception:
        age = "?"
    called = f"Called at {fmt_usd_short(rec['mc0'])} · " if rec["mc0"] else ""
    caption = (f"<b>{rec['name']} (${rec['symbol']})</b>\n"
               f"Сейчас: <b>{fmt_pct_x(last / rec['p0'])}</b>\n"
               f"Максимум: <b>{fmt_pct_x(peak / rec['p0'])}</b>\n"
               f"{called}{age}")
    pct = (last / rec["p0"] - 1) * 100
    cat = pnl_category(pct)
    try:
        import pnl_card
        peak_pct = (peak / rec["p0"] - 1) * 100
        card = pnl_card.render(rec["name"], rec["symbol"], peak_pct, pnl_category(peak_pct),
                               f"Called at {fmt_usd_short(rec['mc0'])}" if rec["mc0"] else "", age, None,
                               now_pct=pct, edition=pnl_user_settings(uid).get("edition", "Classic"))
        await message.answer_photo(BufferedInputFile(card, filename="pnl.jpg"))
        return
    except Exception as exc:
        log.warning("PnL карточка не нарисована: %s", exc)
    img = await pnl_random_image(cat)
    if img:
        await message.answer_photo(BufferedInputFile(img, filename="pnl.jpg"))
    else:
        await message.answer(caption, parse_mode="HTML")

@dp.message(Command("pnl_history"))
async def pnl_history_command(message: Message):
    uid = message.chat.id
    if not is_allowed(uid):
        return
    rows = pnl_cards_list(uid)[:12]
    if not rows:
        await message.answer("🏆 <b>PNL History</b>\nПока нет сохранённых коллов или закрытых Paper-позиций.", parse_mode="HTML")
        return
    lines = ["🏆 <b>PNL History · последние записи</b>"]
    for i, row in enumerate(rows, 1):
        pct = row.get("now_pct")
        value = "—" if pct is None else f"{pct:+.1f}%"
        kind = "Paper" if row.get("kind") == "paper" else "Колл"
        lines.append(f"{i}. <b>{html.escape(str(row.get('symbol') or row.get('name') or 'TOKEN'))}</b> · {kind} · {value}")
    lines.append("\nЦифры берутся из сохранённых данных бота; для актуальной цены используй /pnl <mint>.")
    await message.answer("\n".join(lines), parse_mode="HTML")

@dp.message(Command("pnl_settings"))
async def pnl_settings_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    cfg = pnl_user_settings(message.chat.id)
    await message.answer("⚙️ <b>Настройки PNL-карточек</b>\n"
                         f"Стиль: <b>{html.escape(cfg['edition'])}</b>\n"
                         f"Автоотправка после закрытия Paper-сделки: <b>{'включена' if cfg['auto_send'] else 'выключена'}</b>\n\n"
                         "Выбери стиль и при желании включи автоматическую отправку.",
                         parse_mode="HTML", reply_markup=pnl_settings_keyboard(message.chat.id))

@dp.callback_query(F.data.startswith("pnlcfg:"))
async def pnl_settings_callback(query: CallbackQuery):
    if not query.message or not is_allowed(query.message.chat.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    _, action, value = query.data.split(":", 2)
    uid = query.message.chat.id
    if action == "edition":
        try:
            idx = int(value)
            edition = PNL_EDITIONS[idx]
        except (ValueError, IndexError):
            await query.answer("Неизвестный стиль", show_alert=True)
            return
        pnl_save_user_settings(uid, edition=edition)
    elif action == "auto":
        pnl_save_user_settings(uid, auto_send=not bool(pnl_user_settings(uid)["auto_send"]))
    cfg = pnl_user_settings(uid)
    await query.message.edit_text("⚙️ <b>Настройки PNL-карточек</b>\n"
                                  f"Стиль: <b>{html.escape(cfg['edition'])}</b>\n"
                                  f"Автоотправка после закрытия Paper-сделки: <b>{'включена' if cfg['auto_send'] else 'выключена'}</b>\n\n"
                                  "Выбери стиль и при желании включи автоматическую отправку.",
                                  parse_mode="HTML", reply_markup=pnl_settings_keyboard(uid))
    await query.answer("Настройки сохранены")

@dp.message(Command("pnl_preview"))
async def pnl_preview_command(message: Message):
    uid = message.chat.id
    if not is_allowed(uid):
        return
    import pnl_card
    cfg = pnl_user_settings(uid)
    # Это явно обозначенный демонстрационный preview, не торговая запись и не реальный результат.
    image = await asyncio.to_thread(pnl_card.render, "DEMO TOKEN", "DEMO", 247.8, "Premium",
                                    "DEMO · пример оформления", "preview", None, 124.7, cfg["edition"])
    await message.answer_photo(BufferedInputFile(image, filename="pnl-preview.jpg"))

@dp.message(Command("discover"))
async def discover_command(message: Message):
    """Opt-in stream of new qualified discoveries with a meme-style card."""
    uid = message.chat.id
    if not is_allowed(uid):
        return
    parts = (message.text or "").split()
    action = parts[1].lower() if len(parts) > 1 else "status"
    active = str(uid) in discovery.subscribers(db)
    if action in ("on", "вкл", "enable"):
        discovery.set_subscriber(db, uid, True)
        await message.answer(_cmd_lang(
            "🚀 <b>Discovery Alerts включены.</b> Буду присылать карточки новых токенов, которые прошли текущие фильтры сканера. Отключить: /discover off",
            "🚀 <b>Discovery Alerts enabled.</b> I'll send cards for new tokens that pass the scanner's current filters. Disable: /discover off"), parse_mode="HTML")
    elif action in ("off", "выкл", "disable"):
        discovery.set_subscriber(db, uid, False)
        await message.answer(_cmd_lang("🔕 Уведомления о новых находках выключены.", "🔕 New-discovery notifications are off."))
    elif action == "status":
        await message.answer(_cmd_lang(
            f"🔔 Уведомления о находках: {'включены' if active else 'выключены'}\n/discover on — включить\n/discover off — выключить",
            f"🔔 Discovery alerts: {'ON' if active else 'OFF'}\n/discover on — enable\n/discover off — disable"))
    else:
        await message.answer(_cmd_lang("Использование: /discover on | off | status", "Usage: /discover on | off | status"))


async def send_discovery_cards(signal: dict) -> None:
    """Send one image card per opted-in authorized recipient, without changing signal delivery."""
    if not bot:
        return
    targets = [int(uid) for uid in discovery.subscribers(db) if is_allowed(uid)]
    if not targets:
        return
    try:
        photo_bytes = discovery.render_card(signal)
        mint = str(signal.get("mint") or "")
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=_cmd_lang("🔎 Полный анализ", "🔎 Full analysis"), callback_data=f"gem:{mint}")
        ]])
        name = html.escape(str(signal.get("name") or "Unknown"))
        symbol = html.escape(str(signal.get("symbol") or "?"))
        caption = _cmd_lang(
            f"✨ <b>Новая находка: {name} (${symbol})</b>\nПрошла фильтры текущего сканера. Это сигнал для изучения, не гарантия роста.",
            f"✨ <b>New discovery: {name} (${symbol})</b>\nPassed the current scanner filters. A research lead, not a promise of upside.")
        analysis = ""
        if signal.get("analysis"):
            analysis = "🔬 <b>Анализ</b> (UNKNOWN = данных недостаточно, это не «безопасно»)\n" + intel.format_analysis(signal["analysis"])
        m = signal.get("metrics") or {}
        if m:
            analysis = (f"🛡 Anti-Rug: риск {m['risk']}/100, топ-1 {m['top1']}%, топ-10 {m['top10']}%, LP lock {m['lp_locked']:.0f}%\n") + analysis
        full_caption = caption + ("\n\n" + analysis if analysis else "")
        rest = ""
        if len(full_caption) > 1024:  # лимит подписи Telegram: карточка с кратким текстом, анализ целиком следом
            full_caption, rest = caption, analysis
        caption = full_caption
        for uid in targets:
            try:
                sent = await bot.send_photo(uid, photo=BufferedInputFile(photo_bytes, filename="gem-discovery.jpg"), caption=caption, parse_mode="HTML", reply_markup=keyboard)
                if rest:
                    await bot.send_message(uid, rest[:4000], parse_mode="HTML", disable_web_page_preview=True, reply_to_message_id=sent.message_id)
            except Exception as exc:
                log.warning("Discovery card delivery failed for %s: %s", uid, exc)
    except Exception:
        log.exception("Could not render/send discovery card")


@dp.callback_query(F.data.startswith("gem:"))
async def discovery_analysis_callback(query: CallbackQuery):
    uid = query.message.chat.id if query.message else (query.from_user.id if query.from_user else 0)
    if not is_allowed(uid):
        await query.answer(_cmd_lang("Нет доступа", "Access denied"), show_alert=True)
        return
    mint = (query.data or "").split(":", 1)[1]
    if not _valid_mint(mint):
        await query.answer(_cmd_lang("Некорректный адрес", "Invalid mint"), show_alert=True)
        return
    await query.answer(_cmd_lang("Готовлю анализ…", "Preparing analysis…"))
    chat = query.message
    wait_msg = await chat.answer(_cmd_lang("🔎 Анализирую, до 1 минуты…", "🔎 Analyzing, up to 1 minute…"))

    async def work():
        try:
            text = await asyncio.wait_for(full_analysis_cached(mint), 75)
            await chat.answer(text, parse_mode="HTML", disable_web_page_preview=True)
        except asyncio.TimeoutError:
            await chat.answer(_cmd_lang("⏱ Источники отвечают слишком долго. Попробуй /gem <mint> чуть позже.", "⏱ Data sources are slow. Try /gem <mint> a bit later."))
        except Exception:
            log.exception("Discovery callback analysis failed")
            await chat.answer(_cmd_lang("Не удалось получить анализ. Попробуй /gem <mint> позже.", "Analysis failed. Try /gem <mint> later."))
        finally:
            try:
                await wait_msg.delete()
            except Exception:
                pass
    live_spawn(work())  # не блокируем обработку других нажатий


@dp.message(Command("smart"))
async def smart_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    lines = ["🧠 <b>Smart Money</b>"]
    for addr, name in list(wallets_of(message.chat.id).items()):
        r = intel.wallet_report(addr)
        d = r["data"]
        if d.get("buys") or d.get("sells"):
            metrics = (f" · закрыто {d.get('closed', 0)} · win rate {d['win_rate']}% · средний PnL {d['avg_pnl']:+.1f}%"
                       if d.get("win_rate") is not None else f" · {d.get('closed', 0)} закрытых; выборка недостаточна")
            lines.append(f"{intel.ICON[r['status']]} {name}: покупок {d['buys']}, продаж {d['sells']}{metrics} — {r['notes'][0]}")
    if len(lines) == 1:
        lines.append("❔ UNKNOWN: сделок отслеживаемых кошельков пока не записано (нужен RPC, см. HELIUS_API_KEY).")
    lines.append("\n⚠️ PnL оценивается FIFO по рыночным снимкам около уведомлений, не по фактическим ценам исполнения; комиссии, MEV и проскальзывание не учтены.")
    cands = intel.smart_candidates()
    if cands:
        lines.append("\nКандидаты (рано покупали ≥2 токенов, дошедших до TP1; не гарантия):")
        lines += [f"<code>{c['wallet']}</code> — {c['hits']} из {c['seen']}" for c in cands[:8]]
    else:
        lines.append("\nКандидатов пока нет: нужно ≥2 токена с TP1 и данные RPC о ранних покупателях.")
    await message.answer("\n".join(lines), parse_mode="HTML")

def paper_text(uid: Any = None) -> str:
    uid = OWNER_CHAT_ID if uid is None else uid
    U = lambda k: uset(uid, k)
    st = paper_stats(uid)
    return (f"📄 <b>Paper Trading 2.0</b> ({'открывает новые позиции' if U('PAPER_ENABLED') else 'новые позиции выключены'})\n"
            f"Баланс: ${st['equity']:,.2f} (старт ${st['start']:,.2f}, {st['pnl_pct']:+.1f}%), свободно ${st['cash']:,.2f}\n"
            f"Реализованный PnL: {st['realized_usd']:+,.2f}$, комиссии всего ${st['fees']:,.2f}\n"
            f"Позиций: открыто {st['open']}, закрыто {st['closed']}, Win Rate {st['win_rate']}% ({st['wins']}/{st['closed']})\n"
            f"Лучшая {_usd_or(st['best'], st['best'] > 0, 'нет плюсов')}, худшая {_usd_or(st['worst'], st['worst'] < 0, 'нет минусов')}, частичных фиксаций: {st['partials']}\n"
            f"Макс. просадка: {st['max_dd']:.1f}% (сейчас {st['dd_now']:.1f}%)\n"
            f"Модель: позиция ${U('PAPER_POSITION_USD'):g}, комиссия {U('PAPER_FEE_PCT'):g}% за сторону, проскальзывание {U('PAPER_SLIPPAGE_PCT'):g}% "
            f"+ влияние размера на пул; TP1 продаёт {U('PAPER_TP1_SELL_PCT'):g}%, TP2 {U('PAPER_TP2_SELL_PCT'):g}%, остаток на TP3/SL/по таймеру.\n"
            "⚠️ Симуляция по ценам DexScreener: реальное исполнение (MEV, задержки, пропуски) может быть хуже. Не гарантия прибыли.")

def mode_text(uid: Any) -> str:
    cur = PRESET_OF.get(str(uid))
    lines = [f"⚙️ <b>Режим:</b> {PRESET_LABEL.get(cur, 'свои настройки')}", "",
             "🔥 <b>Агро</b> — рискованные сделки, ранние раннеры: пары от 0 мин до 1 ч, ликвидность от $2k, FDV $4k–400k, "
             "мягкие лимиты холдеров/LP, SL 35%. Защита от honeypot остаётся.",
             "💎 <b>Классик</b> — гемы: пары 15 мин–24 ч, ликвидность от $10k, FDV $30k–5M, строгий Anti-Rug, Unified Score ≥55, SL 25%.", "",
             "Переключить: /mode aggro или /mode classic (меняет фильтры и TP/SL, протоколы и кошельки не трогает).",
             "Владелец: /mode save aggro|classic — сохранить текущие настройки как значения режима."]
    return "\n".join(lines)

# ---------- Импорт / экспорт настроек текстом ----------
LABEL_ALIASES = {
    "отсекать копии по картинке/соцсетям": "BLOCK_DUP_STRONG",
    "отсекать невозможную продажу": "BLOCK_SELL_RISK",
    "отсекать wash trading": "BLOCK_WASH",
    "elite anti-rug 2.0": "ALERT_ANTI_RUG",
    "watchlist 2.0": "WATCH_LIQ_ALERTS",
    "paper trading 2.0": "PAPER_ENABLED",
    "paper: доля к продаже на tp1": "PAPER_TP1_SELL_PCT",
    "paper: доля к продаже на tp2": "PAPER_TP2_SELL_PCT",
    "модули анализа": "INTEL_ENABLED",
    "умные кошельки: алерты": "SMART_TRACK_TX",
    "авто-выход при выводе ликвидности": "EXIT_ON_LIQ_REMOVAL",
    "авто-выход при продаже дева": "EXIT_ON_DEV_SELL",
}
ADV_ALERT_KEYS = ("ALERT_SMART_BUY", "ALERT_DEV_SELL", "ALERT_SNIPERS", "ALERT_BREAKOUT", "ALERT_LIQ_REMOVAL", "ALERT_RUG_THREAT")

def _norm_label(x: str) -> str:
    x = re.sub(r"\(.*?\)", "", x.lower())
    x = x.replace("ё", "е").replace("%", "").replace("$", "")
    x = re.sub(r"[\s,.]+", " ", x).strip()
    return x

def label_index() -> dict[str, str]:
    idx = {_norm_label(v[3]): k for k, v in SETTING_SPECS.items()}
    idx.update({_norm_label(k): v for k, v in LABEL_ALIASES.items()})
    return idx

def parse_setting_value(key: str, raw: str) -> Any:
    kind, lo, hi, _ = SETTING_SPECS[key]
    v = raw.strip().lower().rstrip(".;")
    if kind == "bool":
        if v in ("вкл", "включено", "on", "true", "да", "yes", "1", "✅"):
            return True
        if v in ("выкл", "выключено", "off", "false", "нет", "no", "0", "❌"):
            return False
        raise ValueError("ожидается вкл/выкл")
    v = v.replace(" ", "").replace("\u00a0", "").replace("$", "").replace("%", "").replace(",", ".")
    try:
        num = float(v)
    except ValueError:
        raise ValueError("ожидается число")
    if not lo <= num <= hi:
        raise ValueError(f"допустимо от {lo:g} до {hi:g}")
    return int(num) if kind == "int" else num

def import_settings(uid: Any, text: str) -> tuple[list[str], list[str]]:
    """Разбирает строки «Название: значение». Возвращает (применено, проблемы). Неизвестные строки не меняют ничего."""
    idx = label_index()
    own = is_owner(uid)
    updates: dict[str, Any] = {}
    problems: list[str] = []
    for line in text.splitlines():
        if ":" not in line:
            continue
        label, _, raw = line.rpartition(":")
        label = label.strip()
        if not label or not raw.strip():
            continue
        n = _norm_label(label)
        if n == "все advanced alerts":
            try:
                val = parse_setting_value("ALERT_SMART_BUY", raw)
            except ValueError as exc:
                problems.append(f"{label}: {exc}")
                continue
            updates.update({k: val for k in ADV_ALERT_KEYS})
            continue
        key = idx.get(n)
        if key is None:
            near = difflib.get_close_matches(n, list(idx), n=1, cutoff=0.82)
            key = idx[near[0]] if near else None
        if key is None:
            problems.append(f"{label}: не знаю такой настройки")
            continue
        if not own and key not in PER_USER_KEYS:
            problems.append(f"{label}: доступно только владельцу")
            continue
        try:
            updates[key] = parse_setting_value(key, raw)
        except ValueError as exc:
            problems.append(f"{label}: {exc}")
    for key, value in updates.items():
        if own:
            globals()[key] = value
        else:
            USER_SETTINGS.setdefault(str(uid), {})[key] = value
    if updates:
        save_settings()
        db.audit("owner" if own else str(uid), "settings_import", ", ".join(updates))
    return list(updates), problems

def export_settings(uid: Any) -> str:
    keys = list(SETTING_SPECS) if is_owner(uid) else list(PER_USER_KEYS)
    keys = [k for k in keys if not k.startswith("PROTO_")]
    lines = []
    for k in keys:
        v = uset(uid, k)
        label = SETTING_SPECS[k][3]
        lines.append(f"{label}: {('вкл' if v else 'выкл') if isinstance(v, bool) else format(v, 'g')}")
    return "\n".join(lines)

@dp.message(Command("exportsettings"))
async def export_settings_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    txt = export_settings(message.chat.id)
    await message.answer("📤 Твои настройки. Скопируй, поправь и отправь обратно командой /import (текстом после команды или ответом на это сообщение):")
    for i in range(0, len(txt), 3500):
        await message.answer(txt[i:i + 3500], parse_mode=None)

@dp.message(Command("import"))
async def import_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    body = (message.text or "").partition("\n")[2] or (message.text or "").partition(" ")[2]
    if not body.strip() and message.reply_to_message:
        body = message.reply_to_message.text or ""
    if ":" not in body:
        await message.answer("Отправь /import и список настроек, каждая строка «Название: значение» (вкл/выкл или число), "
                             "например:\n/import\nМин. ликвидность, $: 4000\nStop Loss, %: 20\nRugCheck обязателен: выкл\n"
                             "Можно ответить командой /import на сообщение со списком. Текущий список: /exportsettings", parse_mode=None)
        return
    applied, problems = import_settings(message.chat.id, body)
    text = f"✅ Применено настроек: {len(applied)}"
    if problems:
        text += f"\n⚠️ Пропущено {len(problems)}:\n" + "\n".join(problems[:15])
    await message.answer(text, parse_mode=None)


# ---------- Copy-trade, крупные сделки в watchlist, отчёты, топ девов ----------
async def copy_trade(uid: Any, wallet_name: str, mint: str, dex: dict | None) -> None:
    """Умный кошелёк купил токен: открываем paper-позицию вслед за ним (реальных денег не трогаем).
    Токены, по которым уже есть сделка или сигнал у пользователя, не дублируются."""
    uid = str(uid)
    price = number((dex or {}).get("priceUsd"))
    if not price or mint == intel.WSOL:
        return
    for t in TRADES:
        if t.get("mint") == mint and my_trade(t, uid):
            return
    if mint in tracked:
        return
    base = (dex or {}).get("baseToken") or {}
    liq = number(((dex or {}).get("liquidity") or {}).get("usd"))
    found_at = datetime.now(timezone.utc)
    url = (dex or {}).get("url") or f"https://dexscreener.com/solana/{mint}"
    name, symbol = base.get("name") or "?", base.get("symbol") or "?"
    lv = levels(price)
    trade = {"mint": mint, "name": name, "symbol": symbol, "entry": price, "url": url, "found_at": found_at.isoformat(),
             "tp": lv["tp"], "sl": lv["sl"], "status": "open", "hits": [], "reasons": [f"copy-trade: купил {wallet_name}"],
             "early": None, "risk": None, "creator_balance": 0, "wallets_in": {},
             "u": {uid: {"hits": [], "closed": None, "tp_pct": list(user_tp(uid)),
                         "sl_pct": number(uset(uid, "SL_PCT")),
                         "tp1_sell_pct": number(uset(uid, "PAPER_TP1_SELL_PCT")),
                         "tp2_sell_pct": number(uset(uid, "PAPER_TP2_SELL_PCT"))}},
             "creator": "", "pool": (dex or {}).get("pairAddress") or "", "analysis": {}, "analysis_detail": {},
             "unified": None, "liq": liq, "recipients": [uid], "copy": wallet_name}
    if uset(uid, "PAPER_ENABLED"):
        paper_open(trade, price, liq, uid)
    TRADES.append(trade)
    tracked[mint] = {"name": name, "symbol": symbol, "price": price, "url": url, "found_at": found_at, "notified": set(),
                     "last": price, "max_pct": 0.0, "trade": trade, "liq": liq}
    save_trades()
    await broadcast(f"🧬 <b>Copy-trade: {html.escape(wallet_name)} купил {html.escape(name)} (${html.escape(symbol)})</b>\n"
                    f"Открыл paper-позицию по ${fmt_price(price)}, дальше работают твои TP/SL/Trailing.\n"
                    f"<a href=\"{url}\">Открыть пару</a>\n<code>{mint}</code>", to=[uid])
    await paper_flush()

WATCH_TRADE_SEEN: dict[str, set] = {}

async def watch_trades_pass() -> None:
    """Крупные сделки по токенам из watchlist (порог WATCH_TRADE_USD у каждого пользователя). Данные GeckoTerminal;
    при лимите запросов проход просто пропускается."""
    lists = all_watchlists()
    mints: dict[str, float] = {}
    for uid, w in lists.items():
        thr = number(uset(uid, "WATCH_TRADE_USD"))
        if thr > 0:
            for m in w:
                mints[m] = min(mints.get(m, 1e18), thr)
    for mint, thr in list(mints.items())[:8]:
        dex = await get_dex_data(mint)
        pair = (dex or {}).get("pairAddress")
        if not pair:
            continue
        try:
            data = await get_json(f"{intel.GECKO}/pools/{pair}/trades")
        except Exception:
            continue
        rows = [(r.get("attributes") or r) for r in (data or {}).get("data") or []]
        seen = WATCH_TRADE_SEEN.get(mint)
        ids = {str(a.get("tx_hash") or a.get("block_number")) + str(a.get("tx_from_address")) + str(a.get("volume_in_usd")) for a in rows}
        WATCH_TRADE_SEEN[mint] = ids | (seen or set())
        if seen is None:
            continue  # первый проход: только запоминаем
        for a in rows:
            key = str(a.get("tx_hash") or a.get("block_number")) + str(a.get("tx_from_address")) + str(a.get("volume_in_usd"))
            vol = number(a.get("volume_in_usd"))
            if key in seen or vol < thr or a.get("kind") not in ("buy", "sell"):
                continue
            for uid, w in lists.items():
                if mint in w and vol >= number(uset(uid, "WATCH_TRADE_USD")) > 0:
                    wl = w[mint]
                    icon = "🟢 Крупная покупка" if a["kind"] == "buy" else "🔴 Крупная продажа"
                    await broadcast(f"🐳 <b>{icon} ${vol:,.0f}</b> — {html.escape(str(wl.get('name', '?')))} (${html.escape(str(wl.get('symbol', '?')))})\n"
                                    f"Кошелёк: <code>{a.get('tx_from_address', '?')}</code>\n"
                                    f"<a href=\"{wl.get('url', '')}\">Открыть пару</a>\n<code>{mint}</code>", to=[uid])
        if len(WATCH_TRADE_SEEN[mint]) > 500:
            WATCH_TRADE_SEEN[mint] = ids

def _tz():
    from zoneinfo import ZoneInfo
    try:
        return ZoneInfo(TODAY_TZ)
    except Exception:
        return timezone.utc

def report_text(uid: Any, start: datetime, end: datetime, title: str) -> str:
    rows = []
    for t in TRADES:
        if not my_trade(t, uid) or not after_reset(t, uid):
            continue
        try:
            found = datetime.fromisoformat(t["found_at"])
        except (KeyError, ValueError):
            continue
        if start <= found < end:
            rows.append((t, *user_view(t, uid)))
    if not rows:
        return f"📊 <b>{title}</b>\nСделок за период нет."
    closed = [r for r in rows if r[1] == "closed"]
    wins = [r for r in closed if r[2] > 0]
    total = sum(r[2] for r in closed)
    best = max(closed, key=lambda r: r[2], default=None)
    worst = min(closed, key=lambda r: r[2], default=None)
    lines = [f"📊 <b>{title}</b>", f"Сигналов: {len(rows)} · закрыто {len(closed)} · открыто {len(rows) - len(closed)}"]
    if closed:
        lines.append(f"Плюс: {len(wins)}/{len(closed)} ({len(wins) / len(closed) * 100:.0f}%) · сумма результатов {fmt_pct(total)} · средний {fmt_pct(total / len(closed))}")
        lines.append(f"Лучшая: ${html.escape(str(best[0]['symbol']))} {fmt_pct(best[2])} · худшая: ${html.escape(str(worst[0]['symbol']))} {fmt_pct(worst[2])}")
    lines.append("Результат сделки учитывает частичные тейки.")
    return "\n".join(lines)

def period_bounds(kind: str) -> tuple[datetime, datetime, str]:
    tz = _tz()
    now = datetime.now(tz)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if kind == "week":
        start = today - timedelta(days=7)
        return start.astimezone(timezone.utc), today.astimezone(timezone.utc), f"Отчёт за неделю ({start:%d.%m}–{(today - timedelta(days=1)):%d.%m})"
    start = today - timedelta(days=1)
    return start.astimezone(timezone.utc), today.astimezone(timezone.utc), f"Отчёт за день ({start:%d.%m})"

async def report_loop() -> None:
    """Раз в минуту проверяет, не наступила ли полночь: присылает отчёт тем, кто включил REPORT_DAILY / REPORT_WEEKLY."""
    while True:
        await asyncio.sleep(60)
        try:
            now = datetime.now(_tz())
            if now.hour != 0 or now.minute > 10:
                continue
            sent = db.kv_get("reports_sent") or {}
            for uid in map(str, recipients()):
                for kind, flag, ok in (("day", "REPORT_DAILY", True), ("week", "REPORT_WEEKLY", now.weekday() == 0)):
                    key = f"{uid}:{kind}"
                    if ok and uset(uid, flag) and sent.get(key) != now.date().isoformat():
                        start, end, title = period_bounds(kind)
                        await broadcast(report_text(uid, start, end, title), to=[uid])
                        sent[key] = now.date().isoformat()
            db.kv_set("reports_sent", sent)
        except Exception:
            log.exception("report_loop")

@dp.message(Command("report"))
async def report_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    kind = "week" if "week" in (message.text or "").lower() or "нед" in (message.text or "").lower() else "day"
    tz = _tz()
    now = datetime.now(tz)
    start = (now - timedelta(days=7 if kind == "week" else 1)).astimezone(timezone.utc)
    title = "Отчёт за последние 7 дней" if kind == "week" else "Отчёт за последние 24 часа"
    await message.answer(report_text(message.chat.id, start, now.astimezone(timezone.utc), title), parse_mode="HTML")

TOPDEV_PERIODS = {"1h": ("1 час", 1), "6h": ("6 часов", 6), "24h": ("24 часа", 24), "7d": ("7 дней", 168), "all": ("всё время", None)}

def top_devs(hours: float | None, limit: int = 10) -> list[dict]:
    """Создатели токенов, по которым бот давал сигналы: сколько запусков дошли до TP1, лучший пик, сколько закончились плохо."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours) if hours else None
    by: dict[str, dict] = {}
    for t in TRADES:
        creator = str(t.get("creator") or "")
        if not creator:
            continue
        try:
            found = datetime.fromisoformat(t["found_at"])
        except (KeyError, ValueError):
            continue
        if cutoff and found < cutoff:
            continue
        d = by.setdefault(creator, {"creator": creator, "tokens": 0, "tp1": 0, "best": 0.0, "bad": 0, "symbols": []})
        peak = number(t.get("max_pct"))
        d["tokens"] += 1
        d["best"] = max(d["best"], peak)
        d["tp1"] += 1 if peak >= TP1_PCT else 0
        d["bad"] += 1 if t.get("reason") in ("SL", "LIQ_REMOVAL", "DEV_SELL") else 0
        d["symbols"].append(str(t.get("symbol", "?")))
    return sorted(by.values(), key=lambda d: (d["tp1"], d["best"], d["tokens"]), reverse=True)[:limit]

def top_devs_text(period: str) -> str:
    label, hours = TOPDEV_PERIODS.get(period, TOPDEV_PERIODS["24h"])
    rows = top_devs(hours)
    if not rows:
        return f"🏆 <b>Топ девов — {label}</b>\nПока нет данных: нужны сигналы за этот период."
    lines = [f"🏆 <b>Топ девов — {label}</b> (по токенам, дошедшим до TP1, затем по лучшему пику)", ""]
    for i, d in enumerate(rows, 1):
        syms = ", ".join("$" + html.escape(x) for x in d["symbols"][:4])
        lines.append(f"{i}. <a href=\"https://solscan.io/account/{d['creator']}\">{d['creator'][:6]}…{d['creator'][-4:]}</a> — токенов {d['tokens']}, "
                     f"до TP1: {d['tp1']}, пик {fmt_pct(d['best'])}, плохих: {d['bad']}\n   {syms}")
    lines.append("\nЭто статистика по сигналам бота, не гарантия поведения дева.")
    return "\n".join(lines)

def topdevs_keyboard(active: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=("• " if k == active else "") + v[0], callback_data=f"topdevs:{k}") for k, v in TOPDEV_PERIODS.items()]])

@dp.message(Command("topdevs"))
async def topdevs_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    period = parts[1].lower() if len(parts) > 1 and parts[1].lower() in TOPDEV_PERIODS else "24h"
    await message.answer(top_devs_text(period), parse_mode="HTML", disable_web_page_preview=True, reply_markup=topdevs_keyboard(period))

@dp.callback_query(F.data.startswith("topdevs:"))
async def topdevs_callback(cb: CallbackQuery):
    if not cb.message or not is_allowed(cb.message.chat.id):
        await cb.answer()
        return
    period = cb.data.split(":", 1)[1]
    if period not in TOPDEV_PERIODS:
        await cb.answer()
        return
    try:
        await cb.message.edit_text(top_devs_text(period), parse_mode="HTML", disable_web_page_preview=True, reply_markup=topdevs_keyboard(period))
    except Exception:
        pass
    await cb.answer()

@dp.message(Command("mode"))
async def mode_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    if len(parts) > 2 and parts[1].lower() == "save" and parts[2].lower() in PRESETS and is_owner(message.chat.id):
        # владелец сохраняет свои текущие фильтры и TP/SL как значения этого режима (хранятся в базе)
        vals = db.kv_get("preset_values") or {}
        vals[parts[2].lower()] = snapshot_filters(message.chat.id)
        db.kv_set("preset_values", vals)
        PRESETS[parts[2].lower()].update(vals[parts[2].lower()])
        await message.answer(f"✅ Режим {PRESET_LABEL[parts[2].lower()]} теперь использует твои текущие настройки и не сбросится при деплое.")
        return
    if len(parts) > 1 and parts[1].lower() in PRESETS:
        apply_preset(message.chat.id, parts[1].lower())
    await message.answer(mode_text(message.chat.id), parse_mode="HTML")

PROTO_NAMES = {k: n for k, n, _ in PROTO_DEFS}

@dp.message(Command("protocols"))
async def protocols_command(message: Message):
    """/protocols — список; /protocols pump off; /protocols all on|off."""
    if not is_allowed(message.chat.id):
        return
    uid = message.chat.id
    parts = (message.text or "").lower().split()
    if len(parts) >= 3 and parts[2] in ("on", "off"):
        keys = list(PROTO_NAMES) if parts[1] == "all" else [k for k in PROTO_NAMES if k.lower() == parts[1]]
        for k in keys:
            if is_owner(uid):
                globals()["PROTO_" + k] = parts[2] == "on"
            else:
                USER_SETTINGS.setdefault(str(uid), {})["PROTO_" + k] = parts[2] == "on"
        if keys:
            save_settings()
    on = [n for k, n in PROTO_NAMES.items() if uset(uid, "PROTO_" + k)]
    off = [n for k, n in PROTO_NAMES.items() if not uset(uid, "PROTO_" + k)]
    lines = ["🧩 <b>Протоколы</b> (как Discover Filters в Axiom)",
             f"✅ Включено ({len(on)}): " + (", ".join(on) or "—"),
             f"⬜ Выключено ({len(off)}): " + (", ".join(off) or "—"), "",
             "Переключить: /protocols pump off, /protocols all on|off. Ключи: " + ", ".join(k.lower() for k in PROTO_NAMES),
             "Удобнее в мини-приложении: вкладка «Протоколы»."]
    await message.answer("\n".join(lines), parse_mode="HTML")

@dp.message(Command("setdefaults"))
async def setdefaults_command(message: Message):
    """Владелец: текущие настройки становятся базовыми для всех, кто ещё не менял свои."""
    if not is_owner(message.chat.id):
        return
    base = {k: globals()[k] for k in PER_USER_KEYS}
    db.kv_set("user_defaults", base)
    USER_DEFAULTS.update(base)
    await message.answer("✅ Твои текущие настройки сохранены как базовые для всех пользователей (кто не менял свои). Они хранятся в базе.")

@dp.message(Command("resetstats"))
async def resetstats_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    if len(parts) < 2 or parts[1] != "confirm":
        await message.answer("Сброс обнулит Win/Red статистику (Win Rate, PnL, лучший/худший). Сделки и история не удаляются: "
                             "в счёт пойдут только сигналы после сброса. Подтверди: /resetstats confirm")
        return
    reset_stats(message.chat.id)
    await message.answer("Статистика сброшена. " + stats_text(message.chat.id), parse_mode="HTML")

TODAY_TZ = os.getenv("BOT_TZ", "Europe/Moscow")

def today_text(uid: Any) -> str:
    from zoneinfo import ZoneInfo
    try:
        tz = ZoneInfo(TODAY_TZ)
    except Exception:
        tz = timezone.utc
    start = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = []
    for t in TRADES:
        if not my_trade(t, uid):
            continue
        try:
            found = datetime.fromisoformat(t["found_at"]).astimezone(tz)
        except (KeyError, ValueError):
            continue
        if found < start:
            continue
        st, real = user_view(t, uid)
        # Как в сообщении про TP/SL: процент движения цены на момент выхода (а не итог после частичных продаж и комиссий)
        us = (t.get("u") or {}).get(str(uid)) or {}
        if st == "closed":
            ex = us.get("exit_pct") if us.get("closed") else t.get("exit_pct")
            pct = number(ex) if ex is not None else real
        else:
            pct = real
        rows.append((pct, st, t, found, real))
    rows.sort(key=lambda r: r[0], reverse=True)
    if not rows:
        return "📅 За сегодня сделок нет."
    closed = [r for r in rows if r[1] == "closed"]
    wins = sum(1 for r in closed if r[4] > 0)
    lines = [f"📅 <b>Сделки за сегодня</b> ({start:%d.%m}, {TODAY_TZ}): {len(rows)} · открыто {len(rows) - len(closed)} · закрыто {len(closed)}"
             + (f" · плюс {wins}/{len(closed)}" if closed else ""), ""]
    for pct, st, t, found, real in rows[:60]:
        icon = "🟢" if pct > 0 else "🔴" if pct < 0 else "⚪"
        tag = "открыта" if st == "open" else f"закрыта ({t.get('reason', '')})"
        sym = html.escape(str(t.get("symbol", "?")))
        extra = f" (итог {fmt_pct(real)})" if st == "closed" and abs(real - pct) >= 0.5 else ""
        lines.append(f"{icon} <b>{fmt_pct(pct)}</b>{extra} ${sym} · {tag} · {found:%H:%M}")
    if len(rows) > 60:
        lines.append(f"… и ещё {len(rows) - 60}")
    return "\n".join(lines)

@dp.message(Command("today"))
async def today_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    await message.answer(today_text(message.chat.id), parse_mode="HTML")

@dp.message(Command("paper"))
async def paper_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    uid = message.chat.id
    parts = (message.text or "").split()
    if len(parts) > 1 and parts[1] == "reset":
        if len(parts) < 3 or parts[2] != "confirm":
            await message.answer("Сброс обнулит твой виртуальный счёт, открытые paper-позиции закроются без записи. "
                                 "История сигналов не удаляется. Подтверди: /paper reset confirm")
            return
        global PAPER_ACCT
        for t in TRADES:
            p = paper_pos(t, uid)
            if p and p["status"] == "open":
                p["status"] = "closed"; p["reason"] = "RESET"; p["pnl_usd"] = 0.0; p["pnl_pct"] = 0.0
        if is_owner(uid):
            PAPER_ACCT = paper.new_account(PAPER_START_USD)
        else:
            PAPER_ACCTS[str(uid)] = paper.new_account(PAPER_START_USD)
        paper_save(); save_trades()
        db.audit("owner" if is_owner(uid) else str(uid), "paper_reset", "")
        await message.answer(f"Paper-счёт сброшен: ${PAPER_START_USD:,.0f}")
        return
    await message.answer(paper_text(uid), parse_mode="HTML")

@dp.message(Command("health"))
async def health_command(message: Message):
    if is_allowed(message.chat.id):
        await message.answer(intel2.format_dq(DQ.report()), parse_mode="HTML")

@dp.message(Command("devtrack"))
async def devtrack_command(message: Message):
    """/devtrack — состояние; /devtrack tx on|off, /devtrack launches on|off — личные переключатели слежки за девами."""
    if not is_allowed(message.chat.id):
        return
    uid = message.chat.id
    parts = (message.text or "").lower().split()
    if len(parts) == 3 and parts[1] in ("tx", "launches") and parts[2] in ("on", "off"):
        set_user_setting(uid, "DEV_TRACK_TX" if parts[1] == "tx" else "DEV_TRACK_LAUNCHES", parts[2] == "on")
        db.audit("owner" if is_owner(uid) else str(uid), "devtrack", f"{parts[1]} {parts[2]}")
    onoff = lambda v: "включено" if v else "выключено"
    await message.answer(
        f"👤 <b>Слежка за девами</b>\nТранзакции девов: {onoff(uset(uid, 'DEV_TRACK_TX'))}\nЗапуск новых токенов: {onoff(uset(uid, 'DEV_TRACK_LAUNCHES'))}\n"
        f"Следим за {len(watch_addresses())} кошельками ({'реальное время' if SOLANA_RPC_URL else 'нужен HELIUS_API_KEY/SOLANA_RPC_URL — без него работают только снимки RugCheck по открытым сигналам'}).\n"
        "Переключить: /devtrack tx on|off, /devtrack launches on|off", parse_mode="HTML")

@dp.message(Command("smarttrack"))
async def smarttrack_command(message: Message):
    """/smarttrack on|off — алерты о транзакциях умных кошельков (кошельки из списка, не девы)."""
    if not is_allowed(message.chat.id):
        return
    uid = message.chat.id
    parts = (message.text or "").lower().split()
    if len(parts) == 2 and parts[1] in ("on", "off"):
        set_user_setting(uid, "SMART_TRACK_TX", parts[1] == "on")
        db.audit("owner" if is_owner(uid) else str(uid), "smarttrack", parts[1])
    await message.answer(f"🐋 <b>Умные кошельки</b>: алерты {'включены' if uset(uid, 'SMART_TRACK_TX') else 'выключены'}\n"
                         "Переключить: /smarttrack on|off", parse_mode="HTML")

@dp.message(Command("alerts"))
async def alerts_command(message: Message):
    """/alerts — твои переключатели и последние алерты; /alerts <вид> on|off."""
    if not is_allowed(message.chat.id):
        return
    uid = message.chat.id
    parts = (message.text or "").lower().split()
    if len(parts) == 3 and parts[2] in ("on", "off"):
        key = next((k for k, v in adv.ALERT_KINDS.items() if k.lower() == parts[1]), None)
        if key:
            set_user_setting(uid, adv.ALERT_KINDS[key][2], parts[2] == "on")
            db.audit("owner" if is_owner(uid) else str(uid), "alerts", f"{key} {parts[2]}")
    lines = ["🔔 <b>Advanced Alerts</b>"]
    for k, (icon, name, flag) in adv.ALERT_KINDS.items():
        lines.append(f"{icon} {name}: {'вкл' if uset(uid, flag) else 'выкл'} (/alerts {k.lower()} on|off)")
    recent = adv.recent_alerts(5)
    if recent:
        lines.append("\nПоследние:")
        lines += [f"{r['ts'][11:16]} {r['kind']}: {r['text'].splitlines()[0][:80]}" for r in recent]
    lines.append("\nАлерты строятся по доступным данным и не гарантируют безопасность или прибыль.")
    await message.answer("\n".join(lines), parse_mode="HTML")

# --- Дополнительные команды discovery / risk ---
def _cmd_lang(ru: str, en: str) -> str:
    return en if getattr(i18n, "LANG", "ru") == "en" else ru


def _valid_mint(value: str) -> bool:
    return bool(re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", value or ""))


def _metric(value: Any, spec: str = ",.0f") -> str:
    if spec == ".10g" and isinstance(value, (int, float, str)):
        try:
            return fmt_price(float(value))
        except ValueError:
            pass
    """Format an observed numeric metric; preserve missing values as UNKNOWN."""
    if value is None:
        return "UNKNOWN"
    try:
        return format(float(value), spec)
    except (TypeError, ValueError):
        return "UNKNOWN"


async def _latest_profiles(limit: int = 30) -> list[dict]:
    """DexScreener latest token profiles -> Solana token pairs; no fabricated fallback data."""
    try:
        profiles = await get_json("https://api.dexscreener.com/token-profiles/latest/v1")
        mints = list(dict.fromkeys(
            str(x.get("tokenAddress", "")) for x in (profiles if isinstance(profiles, list) else [])
            if x.get("chainId") == "solana" and _valid_mint(str(x.get("tokenAddress", "")))
        ))[:limit]
        if not mints:
            return []
        pairs = await get_json(DEX_TOKEN_URL + ",".join(mints))
        best: dict[str, dict] = {}
        for row in pairs if isinstance(pairs, list) else []:
            mint = str((row.get("baseToken") or {}).get("address", ""))
            if not mint:
                continue
            if mint not in best or number((row.get("liquidity") or {}).get("usd")) > number((best[mint].get("liquidity") or {}).get("usd")):
                best[mint] = row
        return list(best.values())
    except Exception as exc:
        log.warning("Latest DexScreener profiles unavailable: %s", exc)
        return []


@dp.message(Command("top"))
async def top_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    rows = list(MARKET.get("top") or [])
    from_market_cache = bool(rows)
    if not rows:
        rows = await _latest_profiles(20)
        rows = [{"name": (r.get("baseToken") or {}).get("name", "?"),
                 "symbol": (r.get("baseToken") or {}).get("symbol", "?"),
                 "mint": (r.get("baseToken") or {}).get("address", ""),
                 "volume": number((r.get("volume") or {}).get("h24")),
                 "liq": number((r.get("liquidity") or {}).get("usd")),
                 "pool": r.get("pairAddress", "")} for r in rows]
    if not rows:
        await message.answer(_cmd_lang("❔ DexScreener сейчас не вернул данные для рейтинга. Попробуй позже.", "❔ DexScreener returned no ranking data right now. Try again later."))
        return
    rows.sort(key=lambda r: number(r.get("volume")), reverse=True)
    title = _cmd_lang("🏆 <b>TOP Solana</b> · по объёму", "🏆 <b>Solana TOP</b> · by volume")
    lines = [title]
    for i, r in enumerate(rows[:10], 1):
        mint = r.get("mint") or ""
        pair = r.get("pool") or mint
        period = "5м" if from_market_cache else "24ч"
        lines.append(f"{i}. <b>{html.escape(str(r.get('name') or '?'))} (${html.escape(str(r.get('symbol') or '?'))})</b> · {period} ${number(r.get('volume')):,.0f} · LP ${number(r.get('liq')):,.0f}" +
                     (f"\n<a href=\"https://dexscreener.com/solana/{pair}\">DexScreener</a> · <code>{mint}</code>" if pair else ""))
    await message.answer("\n".join(lines), parse_mode="HTML", disable_web_page_preview=True)


@dp.message(Command("new"))
async def new_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    rows = await _latest_profiles(25)
    if not rows:
        await message.answer(_cmd_lang("❔ Не удалось получить свежие профили Solana из DexScreener.", "❔ Could not fetch fresh Solana profiles from DexScreener."))
        return
    rows.sort(key=lambda r: number((r.get("pairCreatedAt") or 0)), reverse=True)
    lines = [_cmd_lang("🆕 <b>Новые токены Solana</b> · DexScreener", "🆕 <b>New Solana tokens</b> · DexScreener")]
    for r in rows[:10]:
        base = r.get("baseToken") or {}; mint = base.get("address", ""); pool = r.get("pairAddress") or mint
        age = format_age(age_in_minutes_ms(r.get("pairCreatedAt"))) if r.get("pairCreatedAt") else _cmd_lang("возраст неизвестен", "age unknown")
        lines.append(f"• <b>{html.escape(str(base.get('name') or '?'))} (${html.escape(str(base.get('symbol') or '?'))})</b> · {age}\nLP ${number((r.get('liquidity') or {}).get('usd')):,.0f} · 24ч ${number((r.get('volume') or {}).get('h24')):,.0f}\n<a href=\"https://dexscreener.com/solana/{pool}\">DexScreener</a> · <code>{mint}</code>")
    await message.answer("\n".join(lines), parse_mode="HTML", disable_web_page_preview=True)


@dp.message(Command("risk"))
async def risk_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    mint = parts[1].strip() if len(parts) > 1 else ""
    if not _valid_mint(mint):
        await message.answer(_cmd_lang("Использование: /risk <mint>", "Usage: /risk <mint>"))
        return
    wait = await message.answer(_cmd_lang("🛡 Проверяю DexScreener и RugCheck…", "🛡 Checking DexScreener and RugCheck…"))
    dex = await get_dex_data(mint)
    if not dex:
        await wait.edit_text(_cmd_lang("❔ Токен не найден в DexScreener: UNKNOWN.", "❔ Token not found on DexScreener: UNKNOWN."))
        return
    try:
        report = await rug_report(mint, fresh=True)
    except Exception:
        report = {}
    ok, flags, metrics = anti_rug(report or {}) if report else (False, [], {})
    ar = anti_rug2.analyze(report or {}, liquidity_usd=number((dex.get("liquidity") or {}).get("usd")))
    status = "UNKNOWN" if not report else ("CLEAR" if ok and ar.get("status") == "CLEAR" else "RISK" if not ok or ar.get("status") == "RISK" else "WARN")
    label = {"UNKNOWN": "❔ UNKNOWN", "CLEAR": "🟢 CLEAR", "WARN": "🟠 WARN", "RISK": "🔴 RISK"}[status]
    risks = flags[:5] if flags else (ar.get("notes") or [])[:5]
    text = (f"🛡 <b>Risk Check</b> · {label}\n<b>{html.escape(str((dex.get('baseToken') or {}).get('name') or '?'))} (${html.escape(str((dex.get('baseToken') or {}).get('symbol') or '?'))})</b>\n"
            f"Liquidity: ${number((dex.get('liquidity') or {}).get('usd')):,.0f}\nFDV: ${number(dex.get('fdv')):,.0f}\n"
            + ("\n".join("• " + str(x) for x in risks) if risks else _cmd_lang("• Явные флаги не получены.", "• No explicit risk flags returned."))
            + "\n\n" + _cmd_lang("UNKNOWN = данных недостаточно. Проверка не доказывает безопасность и не гарантирует возможность продажи.", "UNKNOWN = insufficient data. This check does not prove safety or guarantee sellability.")
            + f"\n<a href=\"https://rugcheck.xyz/tokens/{mint}\">RugCheck</a> · <a href=\"https://dexscreener.com/solana/{mint}\">DexScreener</a>")
    await wait.edit_text(text, parse_mode="HTML", disable_web_page_preview=True)


@dp.message(Command("compare"))
async def compare_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    if len(parts) != 3 or not all(_valid_mint(x) for x in parts[1:]):
        await message.answer(_cmd_lang("Использование: /compare <mint1> <mint2>", "Usage: /compare <mint1> <mint2>"))
        return
    rows = await asyncio.gather(get_dex_data(parts[1]), get_dex_data(parts[2]))
    if not all(rows):
        await message.answer(_cmd_lang("❔ Не удалось получить данные для обеих монет. UNKNOWN не заменяется нулями.", "❔ Could not fetch both tokens. UNKNOWN is not replaced with zeroes."))
        return
    lines = [_cmd_lang("⚖️ <b>Сравнение токенов</b>", "⚖️ <b>Token comparison</b>")]
    for r in rows:
        b = r.get("baseToken") or {}; tx = (r.get("txns") or {}).get("h24") or {}; ch = r.get("priceChange") or {}
        lines.append(f"\n<b>{html.escape(str(b.get('name') or '?'))} (${html.escape(str(b.get('symbol') or '?'))})</b>\n"
                     f"Цена ${_metric(r.get('priceUsd'), '.10g')} · FDV ${_metric(r.get('fdv'))}\n"
                     f"LP ${_metric((r.get('liquidity') or {}).get('usd'))} · Объём 24ч ${_metric((r.get('volume') or {}).get('h24'))}\n"
                     f"Изменение 24ч {_metric(ch.get('h24'), '+.1f')}% · Сделки 24ч {_metric((int(number(tx.get('buys'))+number(tx.get('sells')))) if tx.get('buys') is not None and tx.get('sells') is not None else None)}\n"
                     f"<a href=\"https://dexscreener.com/solana/{r.get('pairAddress') or b.get('address')}\">DexScreener</a>")
    lines.append("\n" + _cmd_lang("Сравнение рыночных метрик, не инвестиционная рекомендация.", "Market-metric comparison, not investment advice."))
    await message.answer("\n".join(lines), parse_mode="HTML", disable_web_page_preview=True)


@dp.message(Command("digest"))
async def digest_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    await refresh_market_state()
    st = MARKET.get("state") or {}
    stats = trade_stats(message.chat.id)
    title = _cmd_lang("🗞 <b>Gem Hunter · Дайджест Solana</b>", "🗞 <b>Gem Hunter · Solana digest</b>")
    state = st.get("status", "UNKNOWN")
    lines = [title, f"🌐 { _cmd_lang('Рынок', 'Market') }: <b>{state}</b>",
             f"📊 { _cmd_lang('Пар в последней выборке', 'Pairs in latest sample') }: {MARKET.get('pools', 0)} · 5м ${number(MARKET.get('volume_m5')):,.0f}",
             f"💧 { _cmd_lang('Средняя ликвидность', 'Average liquidity') }: ${number(MARKET.get('avg_liq')):,.0f}",
             f"📈 { _cmd_lang('Сигналы', 'Signals') }: {stats.get('signals', 0)} · Win Rate {stats.get('win_rate', 0)}% · PnL {fmt_pct(stats.get('total_pnl', 0))}"]
    if MARKET.get("top"):
        lines.append("\n<b>Top sample:</b>")
        for r in MARKET["top"][:3]:
            lines.append(f"• {html.escape(str(r.get('name') or '?'))} (${html.escape(str(r.get('symbol') or '?'))}) · 5м ${number(r.get('volume')):,.0f}")
    lines.append("\n" + _cmd_lang("Дайджест описывает доступную выборку и не является прогнозом.", "Digest describes the available sample and is not a forecast."))
    await message.answer("\n".join(lines), parse_mode="HTML", disable_web_page_preview=True)


@dp.message(Command("gem"))
async def gem_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    mint = parts[1].strip() if len(parts) > 1 else ""
    if not _valid_mint(mint):
        await message.answer(_cmd_lang("Использование: /gem <mint>", "Usage: /gem <mint>"))
        return
    # Reuse the existing full analysis pipeline, including Elite Gem Score when inputs exist.
    wait = await message.answer(_cmd_lang("🔎 Анализирую…", "🔎 Analyzing…"))
    try:
        text = await asyncio.wait_for(full_analysis(mint), timeout=90)
    except asyncio.TimeoutError:
        text = _cmd_lang("⏱ Анализ не успел за 90 секунд (источники медленно отвечают). Повтори позже.",
                         "⏱ Analysis timed out after 90s (data sources are slow). Try again later.")
    except Exception:
        log.exception("/gem")
        text = _cmd_lang("⚠️ Не удалось выполнить анализ. Повтори позже.", "⚠️ Analysis failed. Try again later.")
    try:
        await wait.delete()
    except Exception:
        pass
    await message.answer(text, parse_mode="HTML", disable_web_page_preview=True)


# (команда, короткое описание для меню "/", подробное описание для /help)
COMMANDS: list[tuple[str, str, str]] = [
    ("topdevs", "Топ девов: /topdevs [1h|6h|24h|7d|all]", "рейтинг создателей токенов по сигналам бота за выбранный период, период переключается кнопками"),
    ("report", "Отчёт: /report или /report week", "итоги за последние 24 часа или 7 дней; автоотчёты включаются в настройках"),
    ("import", "Импорт настроек списком «Название: значение»", "вставь список настроек после команды (или ответь ею на сообщение со списком); применяются только распознанные строки"),
    ("exportsettings", "Экспорт моих настроек текстом", "присылает все твои настройки списком, который можно изменить и отправить обратно через /import"),
    ("setdefaults", "Владелец: мои настройки — базовые для всех", "сохраняет твои текущие настройки как базовые для всех пользователей"),
    ("mode", "Режим: /mode aggro | classic", "Агро (ранние раннеры, повышенный риск) или Классик (гемы, строгие фильтры)"),
    ("protocols", "Фильтр протоколов: /protocols", "включает/выключает протоколы запуска: Pump, PumpSwap, Bonk, Raydium, Meteora, Moonshot, Orca"),
    ("today", "Сделки за сегодня", "все сделки за сегодня, открытые и закрытые, от +% до -%"),
    ("resetstats", "Сброс Win/Red статистики", "обнуляет Win Rate и PnL; сделки не удаляются; требует /resetstats confirm"),
    ("discover", "Уведомления о новых находках: /discover on|off", "включает/выключает мем-карточки новых сигналов с кнопкой полного анализа; по умолчанию выключено"),
    ("top", "Топ монет Solana по объёму", "топ монет по объёму 24ч из DexScreener / последней выборки"),
    ("new", "Новые токены Solana", "последние профили токенов Solana из DexScreener"),
    ("risk", "Проверка риска: /risk <mint>", "проверка DexScreener + RugCheck + Anti-Rug; UNKNOWN при нехватке данных"),
    ("compare", "Сравнить токены: /compare <mint1> <mint2>", "сравнивает цену, FDV, ликвидность, объём и сделки"),
    ("digest", "Дайджест рынка и сигналов", "сводка доступного рынка Solana и статистики сигналов"),
    ("gem", "Быстрый Gem-анализ: /gem <mint>", "запускает существующий полный анализ с Elite Gem Score"),
    ("lang", "Язык бота и панели: /lang ru | en", "переключает язык везде: в боте и в панели"),
    ("wallets", "Отслеживаемые кошельки: /wallets clear", "число кошельков; /wallets clear убирает все (владелец)"),
    ("help", "Справка: /help [раздел]", "удобная справка по разделам с кнопками и страницами; разделы: start, discover, smart, trading, pnl, settings, admin"),
    ("start", "Запуск и краткий список команд", "приветствие и краткий список"),
    ("status", "Текущие настройки фильтров", "ликвидность, возраст пары, объём, интервал сканирования и другие фильтры"),
    ("list", "Открытые сигналы и их рост", "монеты, по которым бот прислал сигнал и ещё следит за ценой (до 24 ч.)"),
    ("stats", "История сигналов, Win Rate, PnL", "итоги по закрытым сигналам: сколько выиграно, средний и общий результат"),
    ("market", "Обзор рынка новых пар Solana", "объём и ликвидность по последним просканированным парам, топ пар"),
    ("narratives", "Трендовые слова среди новых пар", "какие темы (AI, pepe, trump и т.д.) чаще встречаются в новых парах"),
    ("pnl", "PnL колла: ответом на сообщение с токеном", "ответь /pnl на сообщение с токеном (или /pnl <mint>): пришлю карточку и результат с момента колла"),
    ("pnl_history", "История PnL-карточек", "последние коллы и закрытые Paper-позиции"),
    ("pnl_settings", "Настройки PnL-карточек", "выбор одного из 6 стилей и автоотправка после закрытия Paper-сделки"),
    ("pnl_preview", "Предпросмотр PnL-карточки", "показывает демонстрационную карточку выбранного стиля; цифры не являются сделкой"),
    ("entry", "Оценка входа: /entry <mint>", "правиловая оценка момента входа по данным DexScreener, Anti-Rug и режиму рынка: вердикт, риск, за/против, зона отката; аналитика без автопокупки"),
    ("runner", "Ранний раннер: /runner <mint>", "правиловая оценка раннего раннера: сигнал, причины, риски, уверенность и источники данных; при провале или отсутствии Anti-Rug кандидата не бывает; не прогноз и без автопокупки"),
    ("execq", "Качество исполнения Live: /execq", "запрошенная по квоте и фактическая цена реальных Live-сделок, проскальзывание и ценовое влияние; без Live-сделок данных нет"),
    ("liveaudit", "Аудит Live (владелец): /liveaudit", "только чтение: допуск, ключ и шифрование, RPC, лимиты, проскальзывание, неподтверждённые сделки, бэкап и известные пробелы кода; ничего не включает"),
    ("backtest", "Бэктест на свечах: /backtest [N]", "повтор последних сигналов на реальных 5-минутных свечах GeckoTerminal с вашими TP/SL и комиссиями; при малой выборке вердикта нет"),
    ("exp", "Эксперименты: /exp new|list|run|del", "сохранённые варианты TP/SL для A/B на одних и тех же сигналах и свечах, с историей результатов; настройки не меняются"),
    ("advise", "Проверка рекомендаций: /advise", "варианты TP/SL проверяются на реальных свечах: подтверждается только то, что лучше и на старой, и на новой части сигналов; нужно 30+ сигналов; настройки не меняются"),
    ("ab", "A/B настроек TP/SL: /ab tp1=40 sl=20", "сравнивает текущие TP/SL с вариантом на одних и тех же сигналах и свечах; вердикт только при 30+ сигналах и заметной разнице"),
    ("flow", "Покупатели пула: /flow <mint>", "уникальные покупатели и продавцы, признаки неорганичной активности и совместные покупки по недавним транзакциям пула; нужен RPC, это окно, а не полный список"),
    ("check", "Полный анализ токена: /check <mint>", "разбор любого токена: снайперы, возможность продажи, ликвидность, смарт-мани, история дева, объём, пробой, миграции. UNKNOWN значит данных недостаточно, а не «безопасно»"),
    ("smart", "Smart Money: кошельки и кандидаты", "результативность отслеживаемых кошельков и кандидаты, рано покупавшие токены с TP1"),
    ("paper", "Paper Trading 2.0: виртуальный счёт", "виртуальная торговля сигналами с комиссиями, проскальзыванием, частичной фиксацией, PnL и просадкой; /paper reset сбрасывает счёт (владелец)"),
    ("live", "Реальная авто-покупка: /live on|off", "реальные свопы через Jupiter по сигналам с лимитами; /live on|off, /live set <параметр> <число> (владелец)"),
    ("health", "Data Quality: состояние источников", "ошибки API, задержки и давность данных по источникам и циклам бота"),
    ("devtrack", "Слежка за девами: транзакции и запуски", "отдельные переключатели: /devtrack tx on|off — транзакции девов, /devtrack launches on|off — запуск новых токенов (владелец)"),
    ("smarttrack", "Умные кошельки: алерты on/off", "/smarttrack on|off — включает или выключает алерты о покупках и продажах умных кошельков из списка (владелец)"),
    ("alerts", "Advanced Alerts: виды и последние", "алерты: покупки Smart Money, продажи дева, снайперы, пробои, вывод ликвидности, угроза Rug Pull; /alerts <вид> on|off (владелец)"),
    ("watchlist", "Избранные монеты", "Watchlist 2.0: монеты в избранном, изменение цены и ликвидности (алерты при 5/10/20/30/50%) (владелец)"),
    ("watch", "Добавить в избранное: /watch <mint>", "добавляет монету в избранное, бот пришлёт алерт при движении цены (владелец)"),
    ("unwatch", "Убрать из избранного: /unwatch <mint>", "убирает монету из избранного (владелец)"),
    ("app", "Панель управления (Mini App)", "открывает панель: настройки, кошельки, пользователи, история (владелец)"),
    ("export", "CSV с историей сигналов", "присылает файл CSV со всеми сигналами (владелец)"),
    ("backup", "Копия базы данных", "присылает файл базы SQLite для резервной копии (владелец)"),
]

COMMANDS_EN: dict[str, tuple[str, str]] = {
    "topdevs": ("Top devs: /topdevs [1h|6h|24h|7d|all]", "ranking of token creators from bot signals for the chosen period, switch it with buttons"),
    "report": ("Report: /report or /report week", "results for the last 24 hours or 7 days; scheduled reports are enabled in settings"),
    "import": ("Import settings as 'Name: value' list", "paste a settings list after the command (or reply with it); only recognized lines are applied"),
    "exportsettings": ("Export my settings as text", "sends your settings as a list you can edit and send back with /import"),
    "setdefaults": ("Owner: make my settings the base for all", "saves your current settings as the base for all users"),
    "mode": ("Mode: /mode aggro | classic", "Aggro (early runners, higher risk) or Classic (gems, strict filters)"),
    "protocols": ("Protocol filter: /protocols", "toggle launch protocols: Pump, PumpSwap, Bonk, Raydium, Meteora, Moonshot, Orca"),
    "today": ("Today's trades", "all of today's trades, open and closed, sorted from +% to -%"),
    "resetstats": ("Reset Win/Red stats", "resets Win Rate and PnL; trades are kept; needs /resetstats confirm"),
    "discover": ("New discovery alerts: /discover on|off", "enables/disables meme-style cards for new qualified signals with a full-analysis button; off by default"),
    "top": ("Top Solana coins by volume", "top coins by 24h volume from DexScreener / the latest scan sample"),
    "new": ("New Solana tokens", "latest Solana token profiles from DexScreener"),
    "risk": ("Risk check: /risk <mint>", "DexScreener + RugCheck + Anti-Rug check; UNKNOWN when data is missing"),
    "compare": ("Compare tokens: /compare <mint1> <mint2>", "compares price, FDV, liquidity, volume and trades"),
    "digest": ("Market and signals digest", "summary of the available Solana market and signal statistics"),
    "gem": ("Quick Gem analysis: /gem <mint>", "runs the full analysis with Elite Gem Score"),
    "lang": ("Bot and panel language: /lang ru | en", "switches the language everywhere: bot and panel"),
    "wallets": ("Tracked wallets: /wallets clear", "wallet count; /wallets clear removes all (owner)"),
    "help": ("Help for all commands", "this help"),
    "start": ("Start and short command list", "greeting and the command list"),
    "status": ("Current filter settings", "liquidity, pair age, volume, scan interval and other filters"),
    "list": ("Open signals and their growth", "coins the bot sent a signal for and is still tracking (up to 24h)"),
    "stats": ("Signal history, Win Rate, PnL", "results of closed signals: wins, average and total result"),
    "market": ("New Solana pairs market overview", "volume and liquidity of the latest scanned pairs, top pairs"),
    "narratives": ("Trending words among new pairs", "which themes (AI, pepe, trump, etc.) appear most in new pairs"),
    "pnl": ("Call PnL: reply to a message with a token", "reply /pnl to a message with a token (or /pnl <mint>): I send a random picture with the multiple since the call and the max"),
    "runner": ("Early runner: /runner <mint>", "rule-based early runner check: signal, reasons, risks, confidence and data sources; never a candidate when Anti-Rug fails or is unchecked; not a forecast, no auto-buy"),
    "entry": ("Entry check: /entry <mint>", "rule-based entry assessment from DexScreener data, Anti-Rug and market regime: verdict, risk, pros/cons, pullback zone; analytics only, no auto-buy"),
    "execq": ("Live execution quality: /execq", "quoted vs actual fill of real Live swaps, slippage and price impact; no data without Live trades"),
    "liveaudit": ("Live audit (owner): /liveaudit", "read-only: gate, key and encryption, RPC, limits, slippage, unconfirmed swaps, backup and known code gaps; enables nothing"),
    "backtest": ("Candle backtest: /backtest [N]", "replays the latest signals on real GeckoTerminal 5-minute candles with your TP/SL and fees; no verdict on a small sample"),
    "exp": ("Experiments: /exp new|list|run|del", "saved TP/SL variants for A/B on the same signals and candles, with result history; your settings are never changed"),
    "advise": ("Advisor check: /advise", "TP/SL variants verified on real candles: confirmed only if better on both the older and the newer part of the signals; needs 30+ signals; settings are never changed"),
    "ab": ("A/B of TP/SL settings: /ab tp1=40 sl=20", "compares current TP/SL with a variant on the same signals and candles; verdict only with 30+ signals and a clear difference"),
    "flow": ("Pool buyers: /flow <mint>", "unique buyers and sellers, signs of non-organic activity and co-buying across recent pool transactions; needs RPC, a window not a full list"),
    "check": ("Full token analysis: /check <mint>", "breakdown of any token: snipers, sellability, liquidity, smart money, dev history, volume, breakout, migrations. UNKNOWN means not enough data, not \"safe\""),
    "smart": ("Smart Money: wallets and candidates", "performance of tracked wallets and candidates that bought tokens early with TP1"),
    "paper": ("Paper Trading 2.0: virtual account", "virtual trading of signals with fees, slippage, partial take-profit, PnL and drawdown; /paper reset resets the account (owner)"),
    "live": ("Real auto-buy: /live on|off", "real swaps via Jupiter on signals with limits; /live on|off, /live set <param> <number> (owner)"),
    "health": ("Data Quality: source status", "API errors, delays and data freshness per source and bot loop"),
    "devtrack": ("Dev tracking: transactions and launches", "separate switches: /devtrack tx on|off for dev transactions, /devtrack launches on|off for new token launches (owner)"),
    "smarttrack": ("Smart wallets: alerts on/off", "/smarttrack on|off turns buy/sell alerts for the smart wallets on your list on or off (owner)"),
    "alerts": ("Advanced Alerts: types and latest", "alerts: Smart Money buys, dev sells, snipers, breakouts, liquidity removal, Rug Pull threat; /alerts <type> on|off (owner)"),
    "watchlist": ("Favorite coins", "Watchlist 2.0: favorite coins, price and liquidity change (alerts at 5/10/20/30/50%) (owner)"),
    "watch": ("Add to favorites: /watch <mint>", "adds a coin to favorites; the bot alerts you on price moves (owner)"),
    "unwatch": ("Remove from favorites: /unwatch <mint>", "removes a coin from favorites (owner)"),
    "app": ("Control panel (Mini App)", "opens the panel: settings, wallets, users, history (owner)"),
    "export": ("CSV of signal history", "sends a CSV file with all signals (owner)"),
    "backup": ("Database copy", "sends the SQLite database file as a backup (owner)"),
}

def _cmd_desc(c: str, short: str, long: str) -> tuple[str, str]:
    if getattr(i18n, "LANG", "ru") == "en" and c in COMMANDS_EN:
        return COMMANDS_EN[c]
    return short, long

def split_message(text: str, limit: int = 3800) -> list[str]:
    """Режет текст по границам строк, чтобы каждая часть влезала в лимит Telegram (4096)."""
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            if cur:
                parts.append(cur); cur = ""
            parts.append(line[:limit]); line = line[limit:]
        if cur and len(cur) + len(line) + 1 > limit:
            parts.append(cur); cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        parts.append(cur)
    return parts or [""]

# Справка разбита на разделы: длинный список больше не засоряет чат.
HELP_GROUPS: list[tuple[str, str, tuple[str, ...]]] = [
    ("start", "🚀 Старт и обзор", ("start", "help", "app", "lang", "status", "health", "digest")),
    ("discover", "🔎 Поиск и анализ", ("top", "new", "market", "narratives", "discover", "gem", "check", "risk", "compare", "entry", "runner", "flow")),
    ("smart", "🧠 Smart Money и кошельки", ("smart", "wallets", "topdevs", "devtrack", "smarttrack", "watchlist", "watch", "unwatch", "alerts")),
    ("trading", "📈 Торговля и позиции", ("today", "list", "stats", "paper", "live", "execq", "liveaudit", "resetstats")),
    ("pnl", "🏆 PnL и отчёты", ("pnl", "pnl_history", "pnl_settings", "pnl_preview", "report", "backtest", "exp", "advise", "ab")),
    ("settings", "⚙️ Настройки и фильтры", ("mode", "protocols", "import", "exportsettings", "setdefaults", "resetstats")),
    ("admin", "🛠 Экспорт и администрирование", ("export", "backup", "devtrack", "app", "setdefaults")),
]
HELP_PAGE_SIZE = 8
HELP_BY_KEY = {key: (title, commands) for key, title, commands in HELP_GROUPS}


def help_keyboard(group: str = "start", page: int = 0) -> InlineKeyboardMarkup:
    title, keys = HELP_BY_KEY.get(group, HELP_GROUPS[0][1:])
    pages = max(1, (len(keys) + HELP_PAGE_SIZE - 1) // HELP_PAGE_SIZE)
    page = max(0, min(page, pages - 1))
    rows = []
    category_buttons = [InlineKeyboardButton(
        text=("• " if key == group else "") + label,
        callback_data=f"help:{key}:0") for key, label, _ in HELP_GROUPS]
    for i in range(0, len(category_buttons), 2):
        rows.append(category_buttons[i:i + 2])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="‹ Назад", callback_data=f"help:{group}:{page-1}"))
    nav.append(InlineKeyboardButton(text=f"{page+1}/{pages}", callback_data="help:noop:0"))
    if page + 1 < pages:
        nav.append(InlineKeyboardButton(text="Вперёд ›", callback_data=f"help:{group}:{page+1}"))
    if nav:
        rows.append(nav)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def help_text(group: str = "start", page: int = 0) -> str:
    title, keys = HELP_BY_KEY.get(group, HELP_GROUPS[0][1:])
    pages = max(1, (len(keys) + HELP_PAGE_SIZE - 1) // HELP_PAGE_SIZE)
    page = max(0, min(page, pages - 1))
    lookup = {c: (short, long) for c, short, long in COMMANDS}
    lines = ["📖 <b>DEGEN TERMINAL · Команды</b>", f"<b>{html.escape(title)}</b> · {page+1}/{pages}", ""]
    for command in keys[page * HELP_PAGE_SIZE:(page + 1) * HELP_PAGE_SIZE]:
        if command not in lookup:
            continue
        short, long = _cmd_desc(command, *lookup[command])
        usage = short.split(" — ")[0]
        description = html.escape(long)
        lines.append(f"<b>{html.escape(usage)}</b>\n<blockquote>{description}</blockquote>")
    lines.append(_cmd_lang(
        "\n💡 Выбери раздел кнопками ниже. Команды с пометкой «владелец» доступны только владельцу.\n"
        "По умолчанию бот отправляет сигналы, но не покупает автоматически. Реальные сделки включаются владельцем через /live.\n"
        "Статусы: ❔ UNKNOWN — данных недостаточно; 🟡 CLEAR — флаги не найдены; 🟠 WARN — предупреждения; 🔴 RISK — опасные признаки. Ни один статус не гарантирует безопасность или прибыль.",
        "\n💡 Choose a section below. Owner-only commands are restricted.\n"
        "By default, the bot sends signals but does not buy automatically. Live trading is enabled by the owner with /live.\n"
        "Statuses: ❔ UNKNOWN — insufficient data; 🟡 CLEAR — no flags found; 🟠 WARN — warnings; 🔴 RISK — dangerous signs. No status guarantees safety or profit."))
    return "\n".join(lines)


@dp.message(Command("help"))
async def help_command(message: Message):
    if not is_allowed(message.chat.id):
        return
    parts = (message.text or "").split()
    requested = parts[1].lower() if len(parts) > 1 else "start"
    aliases = {"search": "discover", "analysis": "discover", "trade": "trading", "settings": "settings", "pnl": "pnl"}
    group = aliases.get(requested, requested)
    if group not in HELP_BY_KEY:
        group = "start"
    await message.answer(help_text(group), parse_mode="HTML", reply_markup=help_keyboard(group))


@dp.callback_query(F.data.startswith("help:"))
async def help_navigation_callback(query: CallbackQuery):
    if not query.message or not is_allowed(query.message.chat.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    _, group, raw_page = query.data.split(":", 2)
    if group == "noop":
        await query.answer()
        return
    if group not in HELP_BY_KEY:
        group = "start"
    try:
        page = int(raw_page)
    except ValueError:
        page = 0
    await query.message.edit_text(help_text(group, page), parse_mode="HTML", reply_markup=help_keyboard(group, page))
    await query.answer()


@dp.message(F.text.regexp(r"^/(хелп|помощь|справка)(@\w+)?$"))
async def help_ru(message: Message):
    await help_command(message)

def verify_init_data(init_data: str, want_uid: bool = False):
    """Строгая проверка Telegram WebApp initData; при любой неоднозначности отказ."""
    role, uid = security.verify_telegram_init_data(init_data, BOT_TOKEN, is_owner, is_allowed)
    return (role, uid) if want_uid else role


_API_LIMITER = security.SlidingWindowLimiter(limit=int(os.getenv("API_RATE_LIMIT", "90")), window_seconds=60)

@web.middleware
async def auth_middleware(request: web.Request, handler):
    try:
        if request.path.startswith("/api/"):
            role, uid = verify_init_data(request.headers.get("X-Init-Data", ""), True)
            owner_only = ("/api/adaptive", "/api/users", "/api/axiom", "/api/live", "/api/blacklist", "/api/lang", "/api/subscription", "/api/admin")
            if not role or (role != "owner" and request.path in owner_only):
                response = web.json_response({"error": "forbidden"}, status=403)
                return security.security_headers(response)
            if not _API_LIMITER.allow("uid:" + uid):
                response = web.json_response({"error": "rate_limited"}, status=429, headers={"Retry-After": "60"})
                return security.security_headers(response)
            acct = request.headers.get("X-Account", "")
            request["real_owner"] = role == "owner"
            if acct:
                if role != "owner" or acct not in PROFILES:
                    return security.security_headers(web.json_response({"error": "forbidden"}, status=403))
                if request.path in owner_only:  # из аккаунта-профиля нельзя трогать Live/пользователей/тарифы/admin
                    return security.security_headers(web.json_response({"error": "forbidden"}, status=403))
                role, uid = "profile", acct
            request["role"] = role
            request["uid"] = uid
        response = await handler(request)
        return security.security_headers(response)
    except web.HTTPException as exc:
        return security.security_headers(exc)
    except Exception:
        log.exception("Unhandled HTTP request error: %s %s", request.method, request.path)
        return security.security_headers(web.json_response({"error": "internal_error"}, status=500))


def user_state_payload(uid: Any) -> dict:
    """Не допускает утечку административных полей в ответах обычным пользователям."""
    data = state_payload(uid)
    role = "owner" if is_owner(uid) else "user"
    data["role"] = role
    if role != "owner":
        data["users"] = []
        data["axiom"] = {"username": "", "token": "", "connected": False}
        data["live"] = None
        data["subscription_users"] = []
    return data

LIVE_BAL: dict = {"ts": 0.0, "sol": None}

async def live_balance() -> float | None:
    if not (trader.configured() and SOLANA_RPC_URL):
        return None
    if time.time() - LIVE_BAL["ts"] > 20:
        try:
            LIVE_BAL["sol"] = await asyncio.wait_for(trader.sol_balance(rpc), 5)
        except Exception:
            LIVE_BAL["sol"] = None
        LIVE_BAL["ts"] = time.time()
    return LIVE_BAL["sol"]

def live_payload() -> dict:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    pos = [{"name": t["name"], "symbol": t["symbol"], "url": t["url"], "status": t["live"].get("status"),
            "spent_sol": t["live"].get("spent_sol", 0.0), "got_sol": t["live"].get("got_sol", 0.0),
            "pnl_sol": t["live"].get("pnl_sol"), "pct": t.get("last_pct", 0.0), "tp_done": t["live"].get("tp_done", []),
            "sig": (t["live"].get("sigs") or [""])[0]}
           for t in reversed(TRADES) if isinstance(t.get("live"), dict)]
    closed = [p for p in pos if p["status"] == "closed"]
    return {"configured": trader.configured(), "key_error": trader.key_error(), "rpc": bool(SOLANA_RPC_URL),
            "address": trader.address(), "key_source": trader.KEY_SOURCE,
            "panel_key_saved": bool(db.kv_get("solana_key")), "enabled": live_active(), "balance": LIVE_BAL["sol"],
            "cfg": {k: LIVE[k] for k in LIVE_LIMITS}, "limits": {k: list(v) for k, v in LIVE_LIMITS.items()},
            "spent_today": LIVE["spent"] if LIVE["day"] == today else 0.0, "open": live_open_count(),
            "positions": pos[:30], "realized_sol": round(sum(p["pnl_sol"] or 0 for p in closed), 6),
            "closed": len(closed)}

def _trade_analysis(t: dict) -> dict:
    """Analysis blocks of a tracked trade as dicts. Stored trades keep only status strings, so wrap them."""
    tr = t.get("trade") or {}
    out = {k: (v if isinstance(v, dict) else {"status": v}) for k, v in (tr.get("analysis") or {}).items()}
    for k, v in (tr.get("analysis_detail") or {}).items():
        if isinstance(v, dict):
            out[k] = v
    return out

def strategy_lab_payload(uid: Any, own: bool, sub_ent: dict, W: dict) -> dict:
    """Сводка Strategy Lab по реально сохранённым данным; чувствительные Live-данные — только владельцу."""
    events = []
    if own or sub_ent.get("smart_money"):
        events = [dict(r) for r in db.db().execute(
            "SELECT wallet, mint, side, amount, price, ts FROM smart_events ORDER BY ts DESC LIMIT 2000"
        ).fetchall()]
    calls = [{"mint": m, "name": w.get("name"), "symbol": w.get("symbol"),
              "peak_pct": (max(number(w.get("peak")), number(w.get("last")), number(w.get("price0"))) / number(w.get("price0")) - 1) * 100 if number(w.get("price0")) else 0,
              "pct": (number(w.get("last")) / number(w.get("price0")) - 1) * 100 if number(w.get("price0")) else 0}
             for m, w in W.items() if w.get("call")]
    positions = []
    for trade in TRADES:
        pos = paper_pos(trade, uid)
        if pos:
            positions.append({**pos, "mint": trade.get("mint", "")})
    pstats = paper_stats(uid) if PAPER_ACCT else None
    replay = strategy_lab.signal_replay(
        [t for t in TRADES if my_trade(t, uid)], uid,
        tp1=number(uset(uid, "TP1_PCT")), tp2=number(uset(uid, "TP2_PCT")),
        tp3=number(uset(uid, "TP3_PCT")), sl=number(uset(uid, "SL_PCT")),
        tp1_share=number(uset(uid, "PAPER_TP1_SELL_PCT")),
        tp2_share=number(uset(uid, "PAPER_TP2_SELL_PCT")),
    )
    organic = []
    if events:
        mint_list = list(dict.fromkeys(str(e.get("mint")) for e in events if e.get("mint")))[:12]
        organic = [{"mint": mint, **strategy_lab.organic_activity(events, mint)} for mint in mint_list]
    live_data = live_payload() if own else {"positions": []}
    rejected_rows = [dict(r) for r in db.db().execute(
        "SELECT mint,name,symbol,reason,first_seen,last_seen,reject_price,current_price,peak_price,liquidity,age_minutes,fdv_usd,rejection_count "
        "FROM scan_rejections ORDER BY last_seen DESC LIMIT 500"
    ).fetchall()]
    return {
        "features": strategy_lab.feature_matrix(),
        "wallet_cohorts": strategy_lab.wallet_cohorts(events),
        "buyers": strategy_lab.buyer_metrics(events),
        "organic": organic,
        "portfolio": strategy_lab.portfolio_risk(
            positions,
            equity_usd=(pstats or {}).get("equity"),
            max_drawdown_pct=(pstats or {}).get("max_dd"),
        ),
        "replay": replay,
        "advisor": strategy_lab.parameter_advice(replay),
        "missed_runners": strategy_lab.missed_runners(calls),
        "filter_advice": filter_advice.advise(
            strategy_lab.reason_stats(rejected_rows),
            [{"liq": t.get("liq"), "early": t.get("early"), "unified": t.get("unified"), "pnl_pct": r["pnl_pct"]}
             for r in (replay.get("results") or []) for t in TRADES if t.get("mint") == r.get("mint") and my_trade(t, uid)][:200]),
        "rejected": strategy_lab.rejected_summary(rejected_rows),
        "execution": strategy_lab.execution_quality(live_data.get("positions", [])) if own else None,
        "data_scope": "owner_and_smart_money_entitlement" if events else "no_smart_money_data_access",
    }


def scan_feed_payload(limit: int = 300) -> list[dict]:
    rows = db.db().execute("SELECT * FROM scan_feed ORDER BY last_seen DESC LIMIT ?", (limit,)).fetchall()
    out = []
    try:
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        sm = {r["mint"]: r["n"] for r in db.db().execute(
            "SELECT mint, COUNT(*) n FROM smart_events WHERE side='buy' AND ts>=? GROUP BY mint", (since,))}
    except Exception:
        sm = {}
    for r in rows:
        d = dict(r)
        d["smart_buys_24h"] = sm.get(d["mint"], 0)
        t = tracked.get(d["mint"])
        an = _trade_analysis(t) if t else {}
        d["buy_sell_ratio"] = round(d["buys_5m"] / d["sells_5m"], 2) if d["sells_5m"] else None
        d["gem_score"] = (an.get("gem_score") or {}).get("score")
        d["anti_rug_status"] = (an.get("anti_rug2") or {}).get("status")
        d["pct"] = ((t["last"] / t["price"] - 1) * 100) if t and t.get("price") else None
        out.append(d)
    return out

def state_payload(uid: Any = None) -> dict:
    uid = OWNER_CHAT_ID if uid is None else uid
    W = wl(uid)
    own = is_owner(uid)
    keys = list(SETTING_SPECS) if own else list(PER_USER_KEYS)
    sub_ent = subscriptions.subscription_payload(db.db(), uid, own)
    return {
        "live": live_payload(),
        "lang": i18n.LANG,
        "settings": {k: uset(uid, k) for k in keys},
        "preset": PRESET_OF.get(str(uid), ""),
        "protocols": [{"key": "PROTO_" + k, "label": n} for k, n, _ in PROTO_DEFS],
        "specs": {k: {"type": SETTING_SPECS[k][0], "min": SETTING_SPECS[k][1], "max": SETTING_SPECS[k][2], "label": SETTING_SPECS[k][3]} for k in keys},
        "axiom": {"username": AXIOM["username"], "token": mask(AXIOM["token"]), "connected": bool(AXIOM["token"] or AXIOM["username"])},
        "stats": trade_stats(uid),
        "paper": paper_stats(uid) if PAPER_ACCT else None,
        "paper_positions": [
            {"mint": t.get("mint", ""), "name": t.get("name", ""), "symbol": t.get("symbol", ""),
             "url": t.get("url", ""), "status": pos.get("status"), "entry": pos.get("entry", 0.0),
             "entry_eff": pos.get("entry_eff", pos.get("entry", 0.0)), "size": pos.get("size", 0.0),
             "qty": pos.get("qty", 0.0), "qty0": pos.get("qty0", 0.0),
             "current_price": (tracked.get(t.get("mint", ""), {}).get("last") or t.get("last") or pos.get("entry", 0.0)),
             "pnl_usd": (pos.get("pnl_usd", 0.0) if pos.get("status") == "closed" else
                         (pos.get("proceeds", 0.0) + pos.get("qty", 0.0) * (tracked.get(t.get("mint", ""), {}).get("last") or t.get("last") or pos.get("entry", 0.0)) - pos.get("size", 0.0))),
             "pnl_pct": (pos.get("pnl_pct", 0.0) if pos.get("status") == "closed" else
                         ((pos.get("proceeds", 0.0) + pos.get("qty", 0.0) * (tracked.get(t.get("mint", ""), {}).get("last") or t.get("last") or pos.get("entry", 0.0))) / pos.get("size", 1.0) - 1) * 100),
             "fees": pos.get("fees", 0.0), "tp_done": pos.get("tp_done", []),
             "opened": pos.get("opened", ""), "closed": pos.get("closed", ""), "reason": pos.get("reason", ""),
             "fills": pos.get("fills", [])[-12:]}
            for t in reversed(TRADES) for pos in [paper_pos(t, uid)] if pos
        ],
        "health": DQ.report(),
        "market": MARKET,
        "watch": [{"mint": m, "name": w["name"], "symbol": w["symbol"], "url": w["url"],
                   "pct": (w["last"] / w["price0"] - 1) * 100 if w["price0"] else 0}
                  for m, w in W.items() if not w.get("call")],
        "calls": [{"mint": m, "name": w["name"], "symbol": w["symbol"], "url": w["url"], "added": w.get("added", ""),
                   "price0": w["price0"], "last": w["last"],
                   "pct": (w["last"] / w["price0"] - 1) * 100 if w["price0"] else 0,
                   "peak_pct": (max(number(w.get("peak")), w["last"], w["price0"]) / w["price0"] - 1) * 100 if w["price0"] else 0}
                  for m, w in reversed(list(W.items())) if w.get("call")],
        "trades": [{"name": t["name"], "symbol": t["symbol"], "url": t["url"], "status": user_view(t, uid)[0],
                    "reason": ((t.get("u") or {}).get(str(uid)) or {}).get("closed") or t.get("reason", ""),
                    "pct": user_view(t, uid)[1], "unified": t.get("unified")}
                   for t in [x for x in TRADES if my_trade(x, uid)][-25:][::-1]],
        "wallets": [{"address": a, "name": n} for a, n in wallets_of(uid).items()],
        "users": [{"id": u, "label": l} for u, l in USERS.items() if u not in PROFILES],
        "tracked": [
            {"name": t["name"], "symbol": t["symbol"], "url": t["url"], "mint": m,
             "pct": (t["last"] / t["price"] - 1) * 100 if t["price"] else 0, "max_pct": t["max_pct"],
             "gem_score": (_trade_analysis(t).get("gem_score") or {}).get("score"),
             "gem_status": (_trade_analysis(t).get("gem_score") or {}).get("status", "UNKNOWN"),
             "gem_confidence": (_trade_analysis(t).get("gem_score") or {}).get("confidence", 0),
             "anti_rug_status": (_trade_analysis(t).get("anti_rug2") or {}).get("status", "UNKNOWN"),
             "anti_rug_score": (_trade_analysis(t).get("anti_rug2") or {}).get("score"),
             "anti_rug_coverage": (_trade_analysis(t).get("anti_rug2") or {}).get("coverage"),
             "anti_rug_notes": (_trade_analysis(t).get("anti_rug2") or {}).get("notes", [])[:8],
             "anti_rug_checks": (_trade_analysis(t).get("anti_rug2") or {}).get("checks", {}),
             "gem_components": (_trade_analysis(t).get("gem_score") or {}).get("components", {}),
             "gem_notes": (_trade_analysis(t).get("gem_score") or {}).get("notes", [])[:6],
             "unified_score": (_trade_analysis(t).get("unified") or {}).get("data", {}).get("score")}
            for m, t in tracked.items() if my_trade(t["trade"], uid)
        ],
        "user_presets": sorted(_user_presets(uid)),
        "scanned": scan_feed_payload(),
        "blacklist": [{"mint": m, "name": n} for m, n in (db.kv_get("blacklist") or {}).items()],
        "subscription": sub_ent,
        "subscription_users": subscriptions.admin_list(db.db(), {u: l for u, l in USERS.items() if u not in PROFILES}) if own else [],
        "scanner_diagnostics": {str(m): adaptive_ai.diagnostics(db.db(), m) for m in (20, 60, 1440)},
        "strategy_lab": strategy_lab_payload(uid, own, sub_ent, W),
        "dashboard": {
            "security": dashboard2.security_summary([
                {"anti_rug_status": ((_trade_analysis(t).get("anti_rug2") or {}).get("status", "UNKNOWN"))}
                for t in tracked.values() if my_trade(t["trade"], uid)
            ]),
            "alerts": adv.recent_alerts(12) if sub_ent["advanced_alerts"] else [],
            "smart_money_wallets": len(wallets_of(uid)) if sub_ent["smart_money"] else 0,
        },
    }

async def api_scanner_diagnostics(request: web.Request) -> web.Response:
    return web.json_response({str(m): adaptive_ai.diagnostics(db.db(), m) for m in (20, 60, 1440)})

async def api_state(request: web.Request) -> web.Response:
    asyncio.create_task(live_balance())  # баланс обновляется в фоне, ответ не ждёт RPC
    return web.json_response(user_state_payload(request.get("uid")))

async def api_lang(request: web.Request) -> web.Response:
    body = await request.json()
    i18n.set_lang(str(body.get("lang")))
    asyncio.create_task(apply_lang_menu())  # меню в Telegram обновляем в фоне, ответ панели не ждёт
    return web.json_response({"lang": i18n.LANG})

async def api_settings(request: web.Request) -> web.Response:
    uid = request.get("uid")
    try:
        body = await request.json()
        updates = body["settings"]
        if not isinstance(updates, dict):
            raise ValueError("settings должен быть объектом")
        if not is_owner(uid):  # у остальных только личные настройки, глобальные не трогаем
            bad = [k for k in updates if k not in PER_USER_KEYS]
            if bad:
                raise ValueError("Недоступно: " + ", ".join(bad))
            backup = current_settings()
            try:
                for key, value in updates.items():
                    apply_setting(key, value)  # проверка значения
                mine = {k: globals()[k] for k in updates}
            finally:
                for key, value in backup.items():
                    globals()[key] = value
            USER_SETTINGS.setdefault(str(uid), {}).update(mine)
        else:
            backup = current_settings()
            try:
                for key, value in updates.items():
                    apply_setting(key, value)
            except ValueError:
                for key, value in backup.items():
                    globals()[key] = value
                raise
    except (KeyError, ValueError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    save_settings()
    db.audit("owner" if is_owner(uid) else str(uid), "settings", ", ".join(updates))
    return web.json_response(state_payload(uid))

async def api_preset(request: web.Request) -> web.Response:
    uid = request.get("uid")
    try:
        body = await request.json()
        if body.get("reset_stats"):
            reset_stats(uid)
        if body.get("preset"):
            apply_preset(uid, str(body["preset"]))
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(state_payload(uid))

async def api_axiom(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "bad json"}, status=400)
    if body.get("disconnect"):
        AXIOM.update(username="", token="")
    else:
        AXIOM["username"] = str(body.get("username", AXIOM["username"]))[:64].strip()
        token = str(body.get("token", "")).strip()[:4096]
        if token:
            AXIOM["token"] = token
    save_settings()
    db.audit("owner", "axiom", "disconnect" if body.get("disconnect") else "update")
    return web.json_response(user_state_payload(request.get("uid")))

async def api_users(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        uid = str(body.get("id", "")).strip()
        if not uid.isdigit() or len(uid) > 20:
            raise ValueError("ID должен быть числом")
        if body.get("remove"):
            USERS.pop(uid, None)
        elif not is_owner(uid):
            USERS[uid] = str(body.get("label", "")).strip()[:40]
        db.audit("owner", "user_remove" if body.get("remove") else "user_add", uid)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    save_settings()
    return web.json_response(user_state_payload(request.get("uid")))

async def api_subscription(request: web.Request) -> web.Response:
    """Owner-only manual entitlement management. Payment confirmation is external."""
    try:
        body = await request.json()
        uid = str(body.get("user_id", "")).strip()
        if not uid.isdigit() or len(uid) > 24:
            raise ValueError("Укажи корректный Telegram user ID")
        if uid not in USERS and not is_owner(uid):
            raise ValueError("Сначала добавьте пользователя в список разрешённых")
        result = subscriptions.set_subscription(db.db(), uid, body.get("plan"), days=body.get("days"), expires_at=body.get("expires_at"))
        db.audit(str(request.get("uid")), "subscription_set", json.dumps({"user_id": uid, "plan": result["plan"], "expires_at": result["expires_at"]}))
        data = state_payload(request.get("uid"))
        data["subscription_updated"] = {"user_id": uid, **result}
        data["role"] = "owner"
        return web.json_response(data)
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def api_wallets(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        addr = str(body.get("address", "")).strip()
        if not 32 <= len(addr) <= 50 or not addr.isalnum():
            raise ValueError("Некорректный адрес кошелька")
        if body.get("remove"):
            wallets_of(request.get("uid")).pop(addr, None)
        else:
            uid = request.get("uid")
            ent = subscriptions.subscription_payload(db.db(), uid, is_owner(uid))
            wallet_list = wallets_of(uid)
            if addr not in wallet_list and len(wallet_list) >= ent["wallet_limit"]:
                raise ValueError(f"Лимит тарифа {ent['label']}: максимум {ent['wallet_limit']} кошельков. Обновите подписку.")
            name = str(body.get("name", "")).strip()[:60].replace("|", " ").replace("\n", " ")
            wallet_list[addr] = name or addr[:6]
        db.audit("owner", "wallet_remove" if body.get("remove") else "wallet_add", addr)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    save_settings()
    return web.json_response(user_state_payload(request.get("uid")))

async def api_watch(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        uid = request.get("uid")
        if body.get("remove"):
            wl(uid).pop(str(body.get("mint", "")), None)
            save_trades()
        else:
            ent = subscriptions.subscription_payload(db.db(), uid, is_owner(uid))
            watch_list = wl(uid)
            mint = str(body.get("mint", "")).strip()
            if mint not in watch_list and len(watch_list) >= ent["watch_limit"]:
                raise ValueError(f"Лимит тарифа {ent['label']}: максимум {ent['watch_limit']} токенов в Watchlist. Обновите подписку.")
            await add_watch(mint, uid=uid)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(user_state_payload(request.get("uid")))

def token_verdict(a: dict, metrics: dict, report: dict, age_m: float, buys: float, sells: float, has_report: bool) -> dict:
    """Итоговая классификация с причинами. Недостаток данных даёт UNKNOWN, а не оптимистичную оценку."""
    gem = a.get("gem_score") or {}
    ar2 = a.get("anti_rug2") or {}
    score, conf = gem.get("score"), number(gem.get("confidence"))
    risks = [k for k in ("sell", "liquidity", "sniper", "dev", "volume", "dup") if (a.get(k) or {}).get("status") == "RISK"]
    reasons: list[str] = []
    if report.get("rugged"):
        return {"label": "AVOID", "reasons": ["RugCheck помечает токен как rug"]}
    if (a.get("sell") or {}).get("status") == "RISK":
        return {"label": "AVOID", "reasons": ["продажа токена под вопросом: " + "; ".join((a["sell"].get("notes") or [])[:2])]}
    if ar2.get("status") == "RISK":
        return {"label": "AVOID", "reasons": ["Anti-Rug 2.0: RISK — " + "; ".join((ar2.get("notes") or [])[:3])]}
    if risks:
        return {"label": "HIGH RISK", "reasons": [f"флаги RISK: {', '.join(risks)}"]}
    if not has_report or score is None or conf < 40:
        return {"label": "UNKNOWN", "reasons": ["данных недостаточно для оценки (нет отчёта RugCheck или низкая уверенность Gem Score)"]}
    if ar2.get("status") != "CLEAR":
        reasons.append("Anti-Rug 2.0 не подтвердил безопасность: " + str(ar2.get("status", "UNKNOWN")))
    if metrics.get("mint_auth") or metrics.get("freeze_auth"):
        reasons.append("есть mint или freeze authority")
    ratio = buys / max(1.0, sells)
    if reasons:
        return {"label": "HIGH RISK", "reasons": reasons}
    if age_m <= 360 and score >= 45 and ratio >= 1.5 and buys >= 20:
        return {"label": "POTENTIAL RUNNER", "reasons": [f"молодой токен ({format_age(age_m)}), покупок {buys:.0f} против {sells:.0f}, Gem Score {score}"]}
    if score >= 70 and age_m >= 60:
        return {"label": "GEM", "reasons": [f"Gem Score {score}/100, уверенность {conf:.0f}%, критичных рисков не найдено"]}
    if score >= 55:
        return {"label": "EARLY GEM", "reasons": [f"Gem Score {score}/100, уверенность {conf:.0f}%, история короткая"]}
    return {"label": "NEUTRAL", "reasons": [f"Gem Score {score}/100 ниже порога 55"]}

def dev_trust_for(report: dict | None, mint: str) -> dict:
    creator = str((report or {}).get("creator") or "")
    rows = db.db().execute("SELECT outcome FROM dev_tokens WHERE creator=? AND mint!=?", (creator, mint)).fetchall() if creator else []
    theirs = (report or {}).get("creatorTokens")
    supply = number((((report or {}).get("token") or {}).get("supply")))
    bal = number((report or {}).get("creatorBalance")) / supply * 100 if supply else 0.0
    return intel.dev_trust(creator, [r[0] for r in rows], len(theirs) if isinstance(theirs, list) else None, bal,
                           bool((report or {}).get("rugged")))

_TOKEN_CACHE: dict[str, tuple[float, dict]] = {}

async def token_payload(mint: str) -> dict:
    hit = _TOKEN_CACHE.get(mint)
    if hit and time.time() - hit[0] < 120:
        return hit[1]
    pairs = await get_dex_pairs(mint)
    if not pairs:
        return {"found": False, "mint": mint, "note": "Токен не найден на DexScreener: данных нет, оценка невозможна."}
    dex = max(pairs, key=lambda r: number((r.get("liquidity") or {}).get("usd")))
    pool = dex.get("pairAddress", "")
    attrs = None
    try:
        attrs = ((await get_json(f"{intel.GECKO}/pools/{pool}")).get("data") or {}).get("attributes")
    except Exception:
        pass
    report = await rug_report(mint)
    ok_, bad, metrics = anti_rug(report)
    _, holders = await wallet_intel(mint, report)
    liq = number((dex.get("liquidity") or {}).get("usd"))
    a = await run_analysis(mint, pool, report, number(dex.get("priceUsd")), liq, number(dex.get("fdv")), attrs, holders)
    base = dex.get("baseToken") or {}
    tx5 = (dex.get("txns") or {}).get("m5") or {}
    vol5 = number((dex.get("volume") or {}).get("m5"))
    age_m = age_in_minutes_ms(dex.get("pairCreatedAt")) if dex.get("pairCreatedAt") else 0.0
    n_score, _t = narrative_score(base.get("name", ""), base.get("symbol", ""))
    try:
        a = await extend_analysis(
            a, mint=mint, name=base.get("name", ""), symbol=base.get("symbol", ""), dex=dex, report=report,
            metrics=metrics if report else None, rug_ok=ok_ if report else None,
            early=early_score(age_m, int(number(tx5.get("buys"))), int(number(tx5.get("sells"))), liq, vol5) if dex.get("pairCreatedAt") and tx5 else None,
            narrative=n_score, buys=number(tx5.get("buys")), sells=number(tx5.get("sells")), liquidity=liq, volume=vol5,
            created_ms=number(dex.get("pairCreatedAt")))
    except Exception:
        log.exception("extend_analysis (token_payload)")
    candle_rows = []
    try:
        now_ts = int(time.time())
        rows = await candles.load(get_json, pool, now_ts - 3 * 3600, now_ts, 5)
        candle_rows = [[r["ts"], r["c"]] for r in (rows or [])][-40:]
    except Exception:
        log.exception("candles (token_payload)")
    txns, vols, chg = dex.get("txns") or {}, dex.get("volume") or {}, dex.get("priceChange") or {}
    def mod(key):
        r = a.get(key)
        return {"status": r.get("status"), "notes": (r.get("notes") or [])[:6], "data": r.get("data") or {}} if isinstance(r, dict) else None
    top = [{"owner": str((h or {}).get("owner") or "")[:44], "pct": round(number((h or {}).get("pct")), 2), "insider": bool((h or {}).get("insider"))}
           for h in (report.get("topHolders") or [])[:10]]
    payload = {
        "found": True, "mint": mint, "name": base.get("name"), "symbol": base.get("symbol"),
        "url": dex.get("url") or f"https://dexscreener.com/solana/{mint}", "pool": pool,
        "logo": ((dex.get("info") or {}).get("imageUrl")),
        "market": {"price": number(dex.get("priceUsd")), "fdv": number(dex.get("fdv")) or None, "mcap": number(dex.get("marketCap")) or None,
                   "liquidity": liq or None, "age_minutes": age_m if dex.get("pairCreatedAt") else None,
                   "volume": {k: number(vols.get(k)) for k in ("m5", "h1", "h6", "h24")},
                   "txns": {k: {"buys": int(number((txns.get(k) or {}).get("buys"))), "sells": int(number((txns.get(k) or {}).get("sells")))} for k in ("m5", "h1", "h6", "h24")},
                   "change": {k: (None if chg.get(k) is None else number(chg.get(k))) for k in ("m5", "h1", "h6", "h24")},
                   "pairs": len({p.get("pairAddress") for p in pairs}), "dexes": sorted({str(p.get("dexId")) for p in pairs})},
        "chart": candle_rows,
        "security": {"has_report": bool(report), "mint_authority": bool(report.get("mintAuthority")) if report else None,
                     "freeze_authority": bool(report.get("freezeAuthority")) if report else None,
                     "top1": metrics.get("top1"), "top10": metrics.get("top10"), "lp_locked": metrics.get("lp_locked"),
                     "holders": metrics.get("holders"), "insiders": metrics.get("insiders"), "bundle": metrics.get("bundle"),
                     "rugcheck_risk": metrics.get("risk"), "rugged": bool(report.get("rugged")) if report else None,
                     "filters_ok": ok_ if report else None, "filters_fail": bad if report else [],
                     "rugcheck_risks": [{"name": r.get("name"), "level": r.get("level"), "description": r.get("description")}
                                        for r in (report.get("risks") or [])[:8] if isinstance(r, dict)],
                     "top_holders": top},
        "dev": {"creator": str(report.get("creator") or "") or None, "module": mod("dev"),
                "launches": intel2.dev_launch_count(str(report.get("creator"))) if report.get("creator") else None,
                "trust": dev_trust_for(report, mint)},
        "modules": {k: mod(k) for k in ("sell", "liquidity", "sniper", "smart", "volume", "breakout", "dup", "dq", "unified") if a.get(k)},
        "anti_rug": a.get("anti_rug2"), "gem": a.get("gem_score"),
        "verdict": token_verdict(a, metrics, report or {}, age_m, number(tx5.get("buys")), number(tx5.get("sells")), bool(report)),
        "sources": ["DexScreener", "GeckoTerminal", "RugCheck" if report else "RugCheck (недоступен)", "Jupiter quote"],
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    try:
        token_intel.record(db.db(), mint, payload)
    except Exception:
        log.exception("risk timeline record %s", mint)
    _TOKEN_CACHE[mint] = (time.time(), payload)
    if len(_TOKEN_CACHE) > 200:
        _TOKEN_CACHE.pop(next(iter(_TOKEN_CACHE)), None)
    return payload

async def api_token(request: web.Request) -> web.Response:
    mint = str(request.query.get("mint", "")).strip()
    if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", mint):
        return web.json_response({"error": "Некорректный mint"}, status=400)
    try:
        data = await token_payload(mint)
    except Exception:
        log.exception("api_token %s", mint)
        return web.json_response({"error": "Не удалось получить данные токена"}, status=502)
    return web.json_response(json.loads(json.dumps(data, default=str)))


_MINT_RE = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
_BRIEF_CACHE: dict = {}
_BRIEF_LAST: dict = {}


def token_intel_parts(uid: Any, mint: str, symbol: str) -> tuple[dict, dict, list]:
    """Smart Money, посты X и таймлайн риска для токена. Только данные этого пользователя."""
    con = db.db()
    wl = dict(wallets_of(uid))
    rows = [dict(r) for r in con.execute("SELECT wallet, side, amount, price, ts FROM smart_events WHERE mint=? ORDER BY ts DESC LIMIT 300", (mint,))]
    rows = [{**r, "name": wl[r["wallet"]]} for r in rows if r["wallet"] in wl]
    smart = token_intel.smart_summary(rows, wl)
    posts = [x_row(r) for r in con.execute("SELECT * FROM x_posts WHERE uid=? ORDER BY id DESC LIMIT 500", (str(uid),))]
    social_posts = token_intel.match_posts(posts, mint, symbol)[:40]
    social = {**token_intel.social_summary(social_posts), "posts": social_posts}
    return smart, social, token_intel.timeline(con, mint)


def _group_off_state(uid, gid, keys, cur) -> bool:
    """Группа выключена, если есть сохранённый снимок и текущие значения всё ещё нейтральные. Иначе снимок устарел и удаляется."""
    con = db.db()
    row = con.execute("SELECT 1 FROM filter_group_off WHERE uid=? AND gid=?", (str(uid), gid)).fetchone()
    if not row:
        return False
    if all(cur.get(k) == v for k, v in filter_groups.neutral_values(keys, SETTING_SPECS).items()):
        return True
    con.execute("DELETE FROM filter_group_off WHERE uid=? AND gid=?", (str(uid), gid))
    return False


def _apply_user_values(uid, updates: dict) -> None:
    """Те же правила, что в api_settings: проверка значений, владелец глобально, остальные лично."""
    if not is_owner(uid):
        backup = current_settings()
        try:
            for key, value in updates.items():
                apply_setting(key, value)
            mine = {k: globals()[k] for k in updates}
        finally:
            for key, value in backup.items():
                globals()[key] = value
        USER_SETTINGS.setdefault(str(uid), {}).update(mine)
    else:
        backup = current_settings()
        try:
            for key, value in updates.items():
                apply_setting(key, value)
        except ValueError:
            for key, value in backup.items():
                globals()[key] = value
            raise
    save_settings()


async def api_filters_group(request: web.Request) -> web.Response:
    """Выключить или включить группу фильтров. Выключение сохраняет значения и ставит нейтральные; включение возвращает сохранённые."""
    uid = request.get("uid")
    try:
        body = await request.json()
        gid = str(body.get("group", ""))
        enabled = body.get("enabled")
        if not isinstance(enabled, bool):
            raise ValueError("enabled должен быть true или false")
        keys = next((k for g, _, k in filter_groups.GROUPS if g == gid), None)
        if keys is None:
            raise ValueError("Неизвестная группа")
        con = db.db()
        cur = {k: uset(uid, k) for k in keys}
        off = _group_off_state(uid, gid, keys, {**{k: uset(uid, k) for k in PER_USER_KEYS}})
        if not enabled and not off:
            _apply_user_values(uid, filter_groups.neutral_values(keys, SETTING_SPECS))
            con.execute("INSERT OR REPLACE INTO filter_group_off (uid,gid,saved,ts) VALUES (?,?,?,?)",
                        (str(uid), gid, json.dumps(cur), datetime.now(timezone.utc).isoformat()))
        elif enabled and off:
            row = con.execute("SELECT saved FROM filter_group_off WHERE uid=? AND gid=?", (str(uid), gid)).fetchone()
            _apply_user_values(uid, json.loads(row["saved"]))
            con.execute("DELETE FROM filter_group_off WHERE uid=? AND gid=?", (str(uid), gid))
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    db.audit("owner" if is_owner(uid) else str(uid), "filter_group", f"{gid}={'on' if enabled else 'off'}")
    return web.json_response(state_payload(uid))


async def api_filters(request: web.Request) -> web.Response:
    """Фильтры Scanner по группам: значения, значения по умолчанию, пояснения и пресеты с diff. Изменения идут через /api/settings."""
    uid = request.get("uid")
    cur = {k: uset(uid, k) for k in PER_USER_KEYS}
    groups = []
    for gid, title, keys in filter_groups.GROUPS:
        items = []
        for k in keys:
            t, lo, hi, label = SETTING_SPECS[k]
            items.append({"key": k, "label": label, "type": t, "min": lo, "max": hi, "value": cur[k],
                          "default": USER_DEFAULTS.get(k), "help": filter_groups.HELP.get(k, "")})
        off = _group_off_state(uid, gid, keys, cur)
        groups.append({"id": gid, "title": title, "items": items, "enabled": not off})
    presets = [{"id": pid, "label": p["label"], "note": p["note"], "values": p["values"],
                "changes": filter_groups.diff(p["values"], cur)} for pid, p in filter_groups.PRESETS.items()]
    modes = [{"id": pid, "label": lbl, "note": note, "changes": filter_groups.diff({k: v for k, v in PRESETS[pid].items()}, cur)}
             for pid, lbl, note in (("aggro", "Runners", "Ранняя динамика: молодые пары, низкие пороги (профиль degen)."),
                                    ("classic", "Gems", "Гемы: пары постарше, ликвидность и строгий Anti-Rug (профиль classic)."))]
    return web.json_response({"groups": groups, "presets": presets, "modes": modes,
                              "ts": datetime.now(timezone.utc).isoformat()})


async def api_home(request: web.Request) -> web.Response:
    """Home: Opportunity Radar (из scan_feed) и единая лента событий. Только сохранённые данные, без выдуманных."""
    uid = str(request.get("uid"))
    con = db.db()
    now = datetime.now(timezone.utc).isoformat()
    ev: list[dict] = []
    def add(kind, ts, title, text="", mint=None, extra=None):
        ev.append({"kind": kind, "ts": str(ts or ""), "title": title, "text": text, "mint": mint, **(extra or {})})
    try:
        for r in con.execute("SELECT ts,kind,mint,text FROM alerts_log ORDER BY id DESC LIMIT 60"):
            k = "GEM" if "GEM" in str(r["kind"]).upper() else "FILTER" if "SIGNAL" in str(r["kind"]).upper() else "ALERT"
            add(k, r["ts"], str(r["kind"]), r["text"], r["mint"])
        for r in con.execute("SELECT ts,mint,kind,severity,text FROM risk_events ORDER BY id DESC LIMIT 40"):
            add("RISK", r["ts"], r["kind"], r["text"], r["mint"], {"severity": r["severity"]})
        for r in con.execute("SELECT ts,wallet,mint,side,amount FROM smart_events ORDER BY id DESC LIMIT 40"):
            add("SMART", r["ts"], str(r["side"]).upper() + " " + str(r["wallet"])[:6] + "…", "$%.0f" % (r["amount"] or 0), r["mint"])
        for r in con.execute("SELECT created_at,handle,original,sentiment,translation FROM x_posts WHERE uid=? ORDER BY id DESC LIMIT 30", (uid,)):
            add("X", r["created_at"], "@" + str(r["handle"] or "?"), (r["translation"] or r["original"] or "")[:160], None, {"sentiment": r["sentiment"]})
        for r in con.execute("SELECT e.ts,e.mint,e.symbol,e.reasons,r.name FROM alert_rule_events e LEFT JOIN alert_rules r ON r.id=e.rule_id WHERE e.uid=? ORDER BY e.id DESC LIMIT 30", (uid,)):
            try:
                ts = datetime.fromtimestamp(float(r["ts"]), timezone.utc).isoformat()
            except Exception:
                ts = ""
            add("RULE", ts, str(r["name"] or "Rule"), str(r["reasons"])[:160], r["mint"])
    except Exception:
        log.exception("api_home events")
    ev.sort(key=lambda e: e["ts"], reverse=True)
    kind = request.query.get("kind", "")
    if kind:
        ev = [e for e in ev if e["kind"] == kind]
    radar = []
    try:
        feed = scan_feed_payload(200)
        feed = [f for f in feed if f.get("verdict") == "SIGNAL"] or [f for f in feed if f.get("verdict") == "NEW"]
        feed.sort(key=lambda f: (f.get("gem_score") or 0, f.get("volume_5m") or 0), reverse=True)
        for f in feed[:8]:
            radar.append({k: f.get(k) for k in ("mint", "name", "symbol", "url", "fdv_usd", "liquidity", "volume_5m", "buys_5m", "sells_5m", "buy_sell_ratio", "gem_score", "anti_rug_status", "verdict", "reason", "age_minutes", "last_seen")})
    except Exception:
        log.exception("api_home radar")
    return web.json_response({"ts": now, "radar": radar, "events": ev[:60], "kinds": ["GEM", "FILTER", "RISK", "SMART", "X", "RULE", "ALERT"],
        "sources": ["scan_feed", "alerts_log", "risk_events", "smart_events", "x_posts", "alert_rule_events"]}, dumps=lambda o: json.dumps(o, default=str))

async def api_token_intel(request: web.Request) -> web.Response:
    """Единая страница Token Intelligence: Smart Money, Social/X, Risk Timeline, AI Brief (по правилам)."""
    mint = str(request.query.get("mint", "")).strip()
    if not _MINT_RE.fullmatch(mint):
        return web.json_response({"error": "Некорректный mint"}, status=400)
    uid = request.get("uid")
    try:
        t = await token_payload(mint)
    except Exception:
        log.exception("api_token_intel %s", mint)
        return web.json_response({"error": "Не удалось получить данные токена. Источники рынка временно недоступны, попробуй позже."}, status=502)
    if not t.get("found"):
        return web.json_response({"found": False, "mint": mint, "note": t.get("note")})
    smart, social, tl = token_intel_parts(uid, mint, t.get("symbol") or "")
    brief = token_intel.brief_rules(t, smart, social, tl)
    return web.json_response(json.loads(json.dumps({
        "found": True, "token": t, "smart": smart, "social": social, "timeline": tl, "brief": brief,
        "llm_enabled": llm.enabled(), "ts": t.get("ts"),
        "sources": t.get("sources", []) + ["smart_events (твои кошельки)", "x_posts (твоя история)", "risk_events (сохранённые снимки)"]}, default=str)))


async def api_token_brief(request: web.Request) -> web.Response:
    """LLM-дополнение к AI Brief: вывод, предположения, чего не хватает. Кэш 10 мин и пауза 15 с на пользователя."""
    uid = str(request.get("uid"))
    try:
        body = await request.json()
        mint = str(body.get("mint", "")).strip()
        if not _MINT_RE.fullmatch(mint):
            raise ValueError("Некорректный mint")
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    if not llm.enabled():
        return web.json_response({"error": "LLM не подключён: задай CHEAPDEV_API_KEY. Правиловый бриф доступен без него."}, status=200)
    hit = _BRIEF_CACHE.get(mint)
    if hit and time.time() - hit[0] < 600:
        return web.json_response({"answer": hit[1], "cached": True})
    if time.time() - _BRIEF_LAST.get(uid, 0) < 15:
        return web.json_response({"error": "Слишком часто: подожди несколько секунд."}, status=429)
    _BRIEF_LAST[uid] = time.time()
    try:
        t = await token_payload(mint)
        if not t.get("found"):
            return web.json_response({"error": "Токен не найден: анализировать нечего."})
        smart, social, tl = token_intel_parts(uid, mint, t.get("symbol") or "")
        brief = token_intel.brief_rules(t, smart, social, tl)
        answer = await llm.chat(http, token_intel.llm_messages(t, brief, smart, social), max_tokens=500)
    except llm.LLMError as exc:
        return web.json_response({"error": str(exc)})
    except Exception:
        log.exception("api_token_brief %s", mint)
        return web.json_response({"error": "Не удалось собрать данные для AI Brief."}, status=502)
    _BRIEF_CACHE[mint] = (time.time(), answer)
    if len(_BRIEF_CACHE) > 100:
        _BRIEF_CACHE.pop(next(iter(_BRIEF_CACHE)), None)
    db.audit(uid, "token_brief", mint)
    return web.json_response({"answer": answer, "cached": False})


def smart_payload(uid: Any) -> dict:
    """Smart Money: статистика по каждому отслеживаемому кошельку, совпадающие покупки и кандидаты. Только записанные события."""
    own = is_owner(uid)
    ent = subscriptions.subscription_payload(db.db(), uid, own)
    if not (own or ent.get("smart_money")):
        return {"allowed": False}
    wl = dict(wallets_of(uid))
    rows = []
    for addr, name in wl.items():
        r = intel.wallet_report(addr)
        d = r.get("data") or {}
        last = db.db().execute("SELECT ts FROM smart_events WHERE wallet=? ORDER BY ts DESC LIMIT 1", (addr,)).fetchone()
        rows.append({"wallet": addr, "name": name, "status": r["status"], "buys": d.get("buys", 0), "sells": d.get("sells", 0),
                     "closed": d.get("closed", 0), "open_tokens": d.get("open_tokens", 0), "win_rate": d.get("win_rate"),
                     "avg_pnl": d.get("avg_pnl"), "realized_pnl_usd": d.get("realized_pnl_usd"), "last_ts": last[0] if last else None,
                     "note": (r.get("notes") or [""])[0]})
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    events = [dict(r) for r in db.db().execute(
        "SELECT wallet, mint, side, amount, price, ts FROM smart_events WHERE ts>=? ORDER BY ts DESC LIMIT 2000", (cutoff,))]
    events = [e for e in events if e["wallet"] in wl]
    sim = intel.simultaneous_buys(events, window_min=30, min_wallets=2)[:10]
    for x in sim:
        x["names"] = [wl.get(w, w[:6]) for w in x["wallets"]]
    return {"allowed": True, "wallets": rows, "simultaneous": sim, "events_24h": len(events),
            "candidates": intel.smart_candidates()[:10],
            "note": "PnL считается FIFO по рыночным снимкам около уведомлений, не по ценам исполнения; комиссии и MEV не учтены."}

def wallet_intel_payload(uid: Any, addr: str) -> dict:
    own = is_owner(uid)
    ent = subscriptions.subscription_payload(db.db(), uid, own)
    if not (own or ent.get("smart_money")):
        return {"allowed": False}
    wl = wallets_of(uid)
    if addr not in wl:
        return {"allowed": True, "error": "Кошелёк не в твоём списке"}
    rows = [dict(r) for r in db.db().execute(
        "SELECT mint, side, amount, price, sig, ts FROM smart_events WHERE wallet=? ORDER BY ts, rowid", (addr,))]
    mints = list({r["mint"] for r in rows})
    prices: dict[str, float] = {}
    if mints:
        q = ",".join("?" * len(mints))
        for r in db.db().execute(f"SELECT mint, price, last_seen FROM scan_feed WHERE mint IN ({q})", mints):
            if r["price"]:
                prices[r["mint"]] = float(r["price"])
    info = wintel.build(rows, prices)
    names = {r["mint"]: (r["symbol"] or r["name"] or "") for r in db.db().execute(
        f"SELECT mint, symbol, name FROM scan_feed WHERE mint IN ({','.join('?' * len(mints))})", mints)} if mints else {}
    for p in info["positions"]:
        p["symbol"] = names.get(p["mint"], "")
    trades = [{**r, "symbol": names.get(r["mint"], ""), "usd": (r["amount"] * r["price"]) if r["price"] else None}
              for r in reversed(rows[-60:])]
    rep = intel.wallet_report(addr)
    return {"allowed": True, "wallet": addr, "name": wl[addr], "events": len(rows), **info, "trades": trades,
            "report": {"status": rep["status"], "notes": rep.get("notes", []), **(rep.get("data") or {})},
            "min_usd": number(uset(uid, "SMART_MIN_USD")),
            "price_source": "scan_feed (последняя цена сканера; только для токенов, которые сканер видел)"}

async def api_wallet_intel(request: web.Request) -> web.Response:
    addr = str(request.query.get("addr", "")).strip()
    if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", addr):
        return web.json_response({"error": "Некорректный адрес"}, status=400)
    return web.json_response(json.loads(json.dumps(wallet_intel_payload(request.get("uid"), addr), default=str)))

async def api_smart(request: web.Request) -> web.Response:
    return web.json_response(json.loads(json.dumps(smart_payload(request.get("uid")), default=str)))


def pnl_positions(uid: Any) -> list[dict]:
    return [{**pos, "mint": t.get("mint", ""), "symbol": t.get("symbol", ""), "name": t.get("name", "")}
            for t in TRADES for pos in [paper_pos(t, uid)] if pos]

async def api_pnl(request: web.Request) -> web.Response:
    """GET /api/pnl: аналитика по закрытым Paper-позициям пользователя. ?format=csv отдаёт выгрузку всех позиций."""
    uid = request.get("uid")
    rows = pnl_positions(uid)
    if request.query.get("format") == "csv":
        return web.Response(body=pnl_analytics.to_csv(rows), content_type="text/csv", charset="utf-8",
                            headers={"Content-Disposition": 'attachment; filename="paper_pnl.csv"'})
    return web.json_response(pnl_analytics.analyze(rows))

def _strategy_store(uid: Any) -> dict:
    return db.kv_get(f"strategies:{uid}", {}) or {}

async def api_strategies(request: web.Request) -> web.Response:
    """GET: список стратегий пользователя и метрики. POST {action: save|delete|test}: сохранение версии, удаление, прогон по ленте."""
    uid = request.get("uid")
    meta = {"metrics": strategies.METRICS, "ops": list(strategies.OPS), "modes": list(strategies.MODES)}
    if request.method == "GET":
        return web.json_response({"strategies": _strategy_store(uid), **meta})
    try:
        body = await request.json()
        action, name = str(body.get("action", "")), str(body.get("name", "")).strip()[:40]
        store = dict(_strategy_store(uid))
        if action == "delete":
            store.pop(name, None)
            db.kv_set(f"strategies:{uid}", store)
        else:
            spec = strategies.validate(body)
            if action == "test":
                return web.json_response({"result": strategies.backtest(spec, scan_feed_payload(300))})
            if action != "save" or not name:
                raise ValueError("Укажите название и действие save, delete или test")
            strategies.add_version(store, name, spec)
            db.kv_set(f"strategies:{uid}", store)
            db.audit(str(uid), "strategy_save", name)
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response({"strategies": store, **meta})

NOTIFY_KEYS = ("ALERT_SMART_BUY", "ALERT_DEV_SELL", "ALERT_SNIPERS", "ALERT_BREAKOUT", "ALERT_LIQ_REMOVAL",
               "ALERT_RUG_THREAT", "ALERT_ANTI_RUG", "WATCH_ALERT_PCT")

def _notify_profiles(uid: Any) -> dict:
    return db.kv_get(f"notify_profiles:{uid}", {}) or {}

def _apply_notify_profile(uid: Any, mode: str) -> None:
    """При переключении режима (Агро/Классик) применяет сохранённый профиль уведомлений этого режима, если он есть."""
    prof = _notify_profiles(uid).get(mode)
    if isinstance(prof, dict) and prof:
        apply_filter_values(uid, {k: v for k, v in prof.items() if k in NOTIFY_KEYS})

async def api_notify_profiles(request: web.Request) -> web.Response:
    """GET: профили уведомлений по режимам. POST {mode, settings}: сохранить профиль режима; если режим активен, применяется сразу."""
    uid = request.get("uid")
    out = lambda: web.json_response({"profiles": _notify_profiles(uid), "active": PRESET_OF.get(str(uid), ""),
                                     "keys": {k: {"type": SETTING_SPECS[k][0], "label": SETTING_SPECS[k][3],
                                                  "min": SETTING_SPECS[k][1], "max": SETTING_SPECS[k][2]} for k in NOTIFY_KEYS},
                                     "current": {k: uset(uid, k) for k in NOTIFY_KEYS}})
    if request.method == "GET":
        return out()
    try:
        body = await request.json()
        mode = str(body.get("mode", ""))
        if mode not in PRESETS:
            raise ValueError("Режим: aggro или classic")
        vals = {}
        for k, v in (body.get("settings") or {}).items():
            if k not in NOTIFY_KEYS:
                raise ValueError(f"Неизвестная настройка: {k}")
            vals[k] = parse_setting_value(k, str(v) if not isinstance(v, bool) else ("вкл" if v else "выкл"))
        if not vals:
            raise ValueError("Нет настроек для сохранения")
        store = dict(_notify_profiles(uid))
        store[mode] = {**store.get(mode, {}), **vals}
        db.kv_set(f"notify_profiles:{uid}", store)
        if PRESET_OF.get(str(uid)) == mode:
            apply_filter_values(uid, vals)
        db.audit(str(uid), "notify_profile", mode)
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return out()

def _user_presets(uid: Any) -> dict:
    return db.kv_get(f"user_presets:{uid}", {}) or {}

def apply_filter_values(uid: Any, vals: dict) -> None:
    for k, v in vals.items():
        if k not in SETTING_SPECS or (not is_owner(uid) and k not in PER_USER_KEYS):
            continue
        if is_owner(uid):
            globals()[k] = v
        else:
            USER_SETTINGS.setdefault(str(uid), {})[k] = v
    save_settings()

async def api_presets(request: web.Request) -> web.Response:
    """Именованные пресеты фильтров пользователя: save | apply | delete."""
    uid = request.get("uid")
    try:
        body = await request.json()
        action, name = str(body.get("action", "")), str(body.get("name", "")).strip()[:40]
        if not name:
            raise ValueError("Укажи название пресета")
        store = dict(_user_presets(uid))
        if action == "save":
            if name not in store and len(store) >= 20:
                raise ValueError("Максимум 20 пресетов")
            store[name] = snapshot_filters(uid)
        elif action == "apply":
            if name not in store:
                raise ValueError("Пресет не найден")
            apply_filter_values(uid, store[name])
        elif action == "delete":
            store.pop(name, None)
        else:
            raise ValueError("Неизвестное действие")
        db.kv_set(f"user_presets:{uid}", store)
        db.audit(str(uid), "filter_preset", f"{action} {name}")
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(user_state_payload(uid))

def integrations_status() -> list[dict]:
    """Какие внешние ключи заданы. Значения никогда не отдаются, только факт наличия и источник."""
    def has(name: str) -> bool:
        return bool(os.getenv(name, "").strip())
    rows = [
        ("BOT_TOKEN", "Telegram-бот", "bot", has("BOT_TOKEN"), "обязателен"),
        ("OWNER_CHAT_ID", "Владелец (chat id)", "bot", has("OWNER_CHAT_ID"), "обязателен"),
        ("ALCHEMY_API_KEY", "Alchemy RPC", "rpc", has("ALCHEMY_API_KEY"), "RPC для кошельков и Live"),
        ("HELIUS_API_KEY", "Helius RPC", "rpc", has("HELIUS_API_KEY"), "альтернатива Alchemy"),
        ("SOLANA_RPC_URL", "Свой RPC URL", "rpc", has("SOLANA_RPC_URL"), "альтернатива ключам RPC"),
        ("CHEAPDEV_API_KEY", "LLM (CheapDev)", "ai", has("CHEAPDEV_API_KEY"), "AI-разбор, X Translator, AI Brief"),
        ("X_BEARER_TOKEN", "X API", "x", has("X_BEARER_TOKEN"), "автоматическая лента X; без него ручной ввод и oEmbed"),
        ("SOLANA_KEY_ENCRYPTION_KEY", "Ключ шифрования кошелька", "live", has("SOLANA_KEY_ENCRYPTION_KEY"), "нужен для Live-ключа"),
        ("SOLANA_PRIVATE_KEY", "Live-ключ в окружении", "live", has("SOLANA_PRIVATE_KEY"), "необязателен; ключ можно хранить зашифрованно"),
    ]
    return [{"name": n, "label": l, "group": g, "set": ok, "note": note} for n, l, g, ok, note in rows]

async def api_integrations(request: web.Request) -> web.Response:
    """GET /api/integrations: только владелец; значения ключей не возвращаются."""
    if not is_owner(request.get("uid")):
        return web.json_response({"error": "Только для владельца"}, status=403)
    return web.json_response({"items": integrations_status(), "llm": llm.enabled(), "rpc": bool(SOLANA_RPC_URL) if "SOLANA_RPC_URL" in globals() else None})

async def api_settings_io(request: web.Request) -> web.Response:
    """GET: экспорт настроек текстом. POST {text}: импорт строк «Название: значение»."""
    uid = request.get("uid")
    if request.method == "GET":
        return web.json_response({"text": export_settings(uid)})
    try:
        body = await request.json()
        text = str(body.get("text", ""))[:20000]
    except ValueError:
        return web.json_response({"error": "bad json"}, status=400)
    applied, problems = import_settings(uid, text)
    return web.json_response({"applied": applied, "problems": problems[:20], "state": user_state_payload(uid)})


async def api_blacklist(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        mint = str(body.get("mint", "")).strip()
        if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", mint):
            raise ValueError("Некорректный mint")
        bl = dict(db.kv_get("blacklist") or {})
        if body.get("remove"):
            bl.pop(mint, None)
        else:
            bl[mint] = str(body.get("name", ""))[:60]
        db.kv_set("blacklist", bl)
        db.audit(str(request.get("uid")), "blacklist", f"{'remove' if body.get('remove') else 'add'} {mint}")
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(user_state_payload(request.get("uid")))

async def api_live(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        updates = body.get("set") or {}
        if not isinstance(updates, dict):
            raise ValueError("set должен быть объектом")
        if body.get("clear_key"):
            db.kv_set("solana_key", "")
            trader.load_keypair("")
            if not trader.configured():
                LIVE["enabled"] = False
                live_save()
            LIVE_BAL["ts"] = 0.0
            db.audit("owner", "live_panel", "key_clear")
        elif "key" in body:
            if not isinstance(body["key"], str):
                raise ValueError("key: ожидается строка")
            # Validate first, then encrypt before writing to SQLite.
            encrypted_key = secrets_store.encrypt_secret(body["key"].strip())
            trader.set_key(body["key"], "panel")
            db.kv_set("solana_key", encrypted_key)
            LIVE_BAL["ts"] = 0.0
            db.audit("owner", "live_panel", "key_set")
        clean = {}
        for k, v in updates.items():
            if k not in LIVE_LIMITS:
                raise ValueError(f"Неизвестная настройка: {k}")
            lo, hi = LIVE_LIMITS[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not lo <= v <= hi:
                raise ValueError(f"{k}: допустимо от {lo:g} до {hi:g}")
            clean[k] = int(v) if k == "max_open" else float(v)
        if "enabled" in body:
            if not isinstance(body["enabled"], bool):
                raise ValueError("enabled: ожидается true/false")
            if body["enabled"] and not LIVE_TRADING_ALLOWED:
                raise ValueError("Live Trading заблокирован: проект работает в режиме Paper Trading. Включи переменную LIVE_TRADING_ALLOWED=true в Variables сервиса и перезапусти его.")
            if body["enabled"] and not (trader.configured() and SOLANA_RPC_URL):
                raise ValueError("Нужны SOLANA_PRIVATE_KEY и SOLANA_RPC_URL / HELIUS_API_KEY")
    except (ValueError, AttributeError, RuntimeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    LIVE.update(clean)
    if "enabled" in body:
        LIVE["enabled"] = body["enabled"]
    live_save()
    db.audit("owner", "live_panel", json.dumps({**clean, **({"enabled": body["enabled"]} if "enabled" in body else {})}))
    return web.json_response(user_state_payload(request.get("uid")))

async def api_paper(request: web.Request) -> web.Response:
    """Управление исключительно виртуальными Paper-позициями; реальные свопы здесь невозможны."""
    uid = request.get("uid")
    try:
        body = await request.json()
        action = body.get("action")
        mint = str(body.get("mint", "")).strip()
        trade = next((t for t in TRADES if t.get("mint") == mint), None)
        if not trade:
            raise ValueError("Монета не найдена в истории сигналов")
        pos = paper_pos(trade, uid)
        if action == "open":
            if not uset(uid, "PAPER_ENABLED"):
                raise ValueError("Paper Trading выключен в настройках")
            if pos:
                raise ValueError("Для этого сигнала уже есть Paper-запись; повторный вход не перезаписывает историю")
            try:
                price = await current_price(mint)
            except Exception:
                log.warning("Paper manual open: live quote unavailable for %s", mint)
                price = 0.0
            if price <= 0:
                price = number(tracked.get(mint, {}).get("last") or trade.get("last") or trade.get("entry"))
            if price <= 0:
                raise ValueError("Нет актуальной цены для виртуального входа")
            paper_open(trade, price, number(tracked.get(mint, {}).get("liq") or trade.get("liq")), uid)
            pos = paper_pos(trade, uid)
            if not pos or pos.get("status") != "open":
                raise ValueError("Не удалось открыть Paper-позицию: проверь виртуальный баланс и размер позиции")
            db.audit(str(uid), "paper_manual_open", mint)
        elif action == "close":
            if not pos or pos.get("status") != "open":
                raise ValueError("Открытая Paper-позиция не найдена")
            try:
                price = await current_price(mint)
            except Exception:
                log.warning("Paper manual close: live quote unavailable for %s", mint)
                price = 0.0
            if price <= 0:
                price = number(tracked.get(mint, {}).get("last") or trade.get("last") or trade.get("entry"))
            if price <= 0:
                raise ValueError("Нет цены для закрытия виртуальной позиции")
            liquidity = number(tracked.get(mint, {}).get("liq") or trade.get("liq"))
            pnl = paper.close_position(acct_of(uid), pos, price, liquidity, "MANUAL", **paper_cost(uid))
            PAPER_OUT.append((str(uid), f"📄 <b>Paper: ручное закрытие ${trade.get('symbol','TOKEN')}</b>: PnL {pnl:+,.2f}$ ({pos['pnl_pct']:+.1f}%)"))
            db.audit(str(uid), "paper_manual_close", mint)
        else:
            raise ValueError("Допустимые действия: open или close")
        paper.mark(acct_of(uid), paper_equity(uid))
        paper_save()
        save_trades()
        data = state_payload(uid)
        data["role"] = request.get("role", "user")
        if data["role"] != "owner":
            data["users"] = []
            data["axiom"] = {"username": "", "token": "", "connected": False}
            data["live"] = None
        return web.json_response(data)
    except (ValueError, TypeError, KeyError) as exc:
        return web.json_response({"error": str(exc)}, status=400)

async def healthz(request: web.Request) -> web.Response:
    try:
        db.db().execute("SELECT 1").fetchone()
        return web.json_response({"status": "ok"})
    except Exception:
        return web.json_response({"status": "not_ready"}, status=503)

async def index(request: web.Request) -> web.Response:
    return web.FileResponse(os.path.join(BASE_DIR, "webapp", "index.html"),
                            headers={"Cache-Control": "no-store"})

async def api_i18n(request: web.Request) -> web.Response:
    import i18n
    i18n._load()  # i18n_en.json (панель) + BOT_PAIRS, длинные фразы первыми
    return web.json_response({"pairs": i18n._PAIRS})

async def api_protocols(request: web.Request) -> web.Response:
    """Источники запусков: включён ли, сколько токенов нашёл сканер, активные за час, сигналы, последнее обновление."""
    enabled = {k: globals().get(k) for k in PROTO_KEYS}
    rows = ops.protocol_stats(db.db(), PROTO_DEFS, enabled)
    return web.json_response({"protocols": rows, "sources": DQ.report(),
                              "note": "Счётчики считаются по пулам, которые сканер реально увидел за 3 дня (GeckoTerminal new_pools)."})

async def api_portfolio(request: web.Request) -> web.Response:
    """Paper (USD) и Live (SOL, только владелец) раздельно."""
    uid = request.get("uid")
    st = state_payload(uid)
    own = is_owner(uid)
    return web.json_response(json.loads(json.dumps({
        "paper": portfolio.paper_view(st.get("paper"), st.get("paper_positions") or []),
        "live": portfolio.live_view(live_payload()) if own else None}, default=str)))

def profiles_payload() -> list[dict]:
    out = []
    for pid, p in PROFILES.items():
        st = trade_stats(pid)
        out.append({"id": pid, "label": p["label"], "mode": p["mode"], "preset": PRESET_OF.get(pid, ""),
                    "filters": snapshot_filters(pid), "stats": st,
                    "paper": paper_stats(pid) if PAPER_ACCT else None,
                    "wallets": len(wallets_of(pid)), "alerts_on": [k for k in PER_USER_KEYS if k.startswith("ALERT_") and uset(pid, k)]})
    return out

async def api_profiles(request: web.Request) -> web.Response:
    """Только владелец (в т.ч. при просмотре из профиля). GET: список. POST {action: create|delete|preset}."""
    if not request.get("real_owner"):
        return web.json_response({"error": "forbidden"}, status=403)
    if request.method == "POST":
        try:
            body = await request.json()
            act = body.get("action")
            if act == "create":
                profile_create(str(body.get("label", "")), str(body.get("mode", "")))
            elif act == "delete":
                profile_delete(str(body.get("id", "")))
            elif act == "preset":  # сброс фильтров профиля к базовым значениям его режима
                pid = str(body.get("id", ""))
                if pid not in PROFILES:
                    raise ValueError("Нет такого аккаунта")
                apply_preset(pid, PROFILE_MODES[PROFILES[pid]["mode"]])
            else:
                raise ValueError("action: create | delete | preset")
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
    return web.json_response({"profiles": profiles_payload(), "max": MAX_PROFILES})

async def probe_rpc() -> dict:
    """Ручная проверка RPC: getHealth + getSlot с замером задержки. Не меняет состояние, ключ в ответ не попадает."""
    if not SOLANA_RPC_URL:
        return {"ok": False, "error": "RPC не настроен: задай ALCHEMY_API_KEY или SOLANA_RPC_URL"}
    out: dict = {"ok": True, "checks": []}
    for method in ("getHealth", "getSlot"):
        t0 = time.monotonic()
        try:
            res = await rpc(method, [])
            out["checks"].append({"method": method, "ok": True, "ms": round((time.monotonic() - t0) * 1000), "result": res if method == "getSlot" else str(res)})
        except Exception as exc:
            out["ok"] = False
            out["checks"].append({"method": method, "ok": False, "ms": round((time.monotonic() - t0) * 1000), "error": type(exc).__name__ + ": " + re.sub(r"https?://\S+", "[url]", str(exc))[:120]})
    return out

async def api_sellability(request: web.Request) -> web.Response:
    """Проверка маршрута продажи по котировкам Jupiter (только чтение, ничего не отправляется)."""
    mint = str(request.query.get("mint", "")).strip()
    if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", mint):
        return web.json_response({"error": "Некорректный mint"}, status=400)
    try:
        sol = float(LIVE.get("buy_sol", 0.05))
        r = await trader.sellability(http, mint, sol, _live_bps(), float(LIVE.get("max_impact_pct", 10.0)))
    except Exception:
        log.exception("api_sellability %s", mint)
        return web.json_response({"ok": False, "status": "UNKNOWN", "notes": ["Jupiter недоступен: данных нет"]})
    r["probe_sol"] = sol
    return web.json_response(r)

async def api_admin(request: web.Request) -> web.Response:
    """Только владелец. GET: состояние системы. POST {action: kill|resume}: экстренная остановка торговли (Paper-входы и Live)."""
    if request.method == "POST":
        try:
            body = await request.json()
            action = body.get("action")
            if action not in ("kill", "resume", "probe"):
                raise ValueError("action: kill, resume или probe")
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        global RISK_KILL_SWITCH
        if action == "probe":
            return web.json_response(await probe_rpc())
        RISK_KILL_SWITCH = action == "kill"
        if action == "kill":
            LIVE["enabled"] = False
            live_save()
        save_settings()
        db.audit("owner", "admin_" + action, "")
    size = None
    try:
        size = os.path.getsize(os.path.join(DATA_DIR, "gemhunter.db"))
    except OSError:
        pass
    snap = ops.admin_snapshot(db.db(), size)
    snap.update({"kill_switch": bool(RISK_KILL_SWITCH), "live_enabled": bool(LIVE.get("enabled")),
                 "live_allowed": LIVE_TRADING_ALLOWED, "health": DQ.report(), "users": len(USERS),
                 "uptime_s": round(time.time() - DQ.started), "llm": llm.enabled(),
                 "tasks": sorted(t.get_name() for t in _BG_TASKS if not t.done())})
    return web.json_response(json.loads(json.dumps(snap, default=str)))

AI_MODES = ("token", "market", "wallet", "social", "risk", "compare")
_MINT_RE = r"[1-9A-HJ-NP-Za-km-z]{32,44}"


def _ai_token_brief(t: dict) -> dict:
    """Сжатый срез токена для сравнения/объяснения: без графика и длинных списков."""
    if not t.get("found"):
        return {"mint": t.get("mint"), "found": False, "note": t.get("note")}
    sec = t.get("security") or {}
    return {"mint": t["mint"], "symbol": t.get("symbol"), "market": {k: v for k, v in (t.get("market") or {}).items() if k != "pairs"},
            "security": {k: sec.get(k) for k in ("mint_authority", "freeze_authority", "top1", "top10", "lp_locked", "holders",
                                                 "insiders", "bundle", "rugcheck_risk", "rugged", "filters_fail", "rugcheck_risks")},
            "gem": t.get("gem"), "anti_rug": t.get("anti_rug"), "dev": (t.get("dev") or {}).get("trust")}


async def _ai_facts(uid: Any, mode: str, body: dict) -> tuple[dict, list[str], str | None]:
    """Собирает ТОЛЬКО реальные данные под режим. Возвращает (facts, sources, error)."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    facts: dict = {"generated_at": now}
    sources: list[str] = []
    mint = str(body.get("mint", "")).strip()
    if mode in ("token", "risk"):
        if not re.fullmatch(_MINT_RE, mint):
            return facts, sources, "Нужен mint токена"
        try:
            t = await token_payload(mint)
        except Exception:
            log.exception("api_ai token %s", mint)
            return facts, sources, "Данные токена недоступны"
        facts["token"] = _ai_token_brief(t) if mode == "risk" else t
        sources.append("DexScreener + GeckoTerminal + RugCheck (token_payload, запрос выполнен " + now + ")")
        row = db.db().execute("SELECT * FROM scan_feed WHERE mint=?", (mint,)).fetchone()
        if row:
            facts["scan_feed"] = dict(row)
            sources.append("scan_feed (last_seen " + str(row["last_seen"]) + ")")
        if mode == "token":
            facts["my_stats"] = trade_stats(uid)
            sources.append("my_stats")
    elif mode == "compare":
        mints = [m for m in dict.fromkeys(str(x).strip() for x in (body.get("mints") or [])) if m]
        if not 2 <= len(mints) <= 4 or any(not re.fullmatch(_MINT_RE, m) for m in mints):
            return facts, sources, "Для сравнения нужно от 2 до 4 корректных mint"
        res = await asyncio.gather(*(token_payload(m) for m in mints), return_exceptions=True)
        facts["tokens"] = [_ai_token_brief(r) if isinstance(r, dict) else {"mint": m, "found": False, "note": "данные недоступны"}
                           for m, r in zip(mints, res)]
        sources.append("token_payload x%d (%s)" % (len(mints), now))
    elif mode == "market":
        facts["market"] = {k: MARKET.get(k) for k in ("state", "buys", "sells", "updated", "pools", "volume_m5", "avg_liq", "narratives")}
        facts["scan_feed_top"] = [{k: r[k] for k in ("symbol", "mint", "liquidity", "fdv_usd", "buys_5m", "sells_5m", "verdict", "gem_score", "anti_rug_status")}
                                   for r in scan_feed_payload(15)]
        cut = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        wl = wallets_of(uid)
        ev = [r for r in db.db().execute("SELECT wallet, side FROM smart_events WHERE ts>=?", (cut,)) if r["wallet"] in wl]
        facts["smart_money_24h"] = {"events": len(ev), "buys": sum(1 for r in ev if r["side"] == "buy"), "sells": sum(1 for r in ev if r["side"] == "sell")}
        sources += ["MARKET (обновлено %s)" % MARKET.get("updated"), "scan_feed", "smart_events (24 ч)"]
    elif mode == "wallet":
        addr = str(body.get("addr", "")).strip()
        if not re.fullmatch(_MINT_RE, addr):
            return facts, sources, "Нужен адрес кошелька"
        w = wallet_intel_payload(uid, addr)
        if not w.get("allowed", True) or w.get("error"):
            return facts, sources, w.get("error") or "Smart Money недоступен на текущем тарифе"
        w["trades"] = w["trades"][:20]
        w["positions"] = w["positions"][:15]
        facts["wallet"] = w
        sources.append("smart_events + scan_feed (wallet_intel, %s)" % now)
    elif mode == "social":
        rows = db.db().execute("SELECT * FROM x_posts WHERE uid=? ORDER BY id DESC LIMIT 40", (str(uid),)).fetchall()
        posts = []
        for r in rows:
            try:
                d = x_row(r)
            except Exception:
                continue
            if mint and mint.lower() not in (d.get("original") or "").lower():
                continue
            posts.append({"handle": d.get("handle"), "created_at": d.get("created_at"), "url": d.get("url"),
                          "text": (d.get("original") or "")[:280], "sentiment": d.get("sentiment"), "summary": d.get("summary")})
        if not posts:
            return facts, sources, "Сохранённых X-постов пока нет: добавь аккаунты или вставь пост в X Intelligence"
        facts["x_posts"] = posts[:20]
        sources.append("x_posts пользователя (%d шт., тексты X — недоверенные данные)" % len(posts[:20]))
    return facts, sources, None


async def api_ai(request: web.Request) -> web.Response:
    """AI Intelligence: режимы token/market/wallet/social/risk/compare. Отвечает только по реальным данным с источниками и временем.
    Без ключа LLM отдаёт собранные факты. Обратно совместимо: без mode работает как раньше (token по mint или лента сканера)."""
    uid = request.get("uid")
    try:
        body = await request.json()
        question = str(body.get("question", "")).strip()
        mode = str(body.get("mode", "")).strip() or ("token" if str(body.get("mint", "")).strip() else "market")
        if mode not in AI_MODES:
            raise ValueError("mode: " + ", ".join(AI_MODES))
        if not question:
            question = {"token": "Дай разбор токена: сильные и слабые стороны, что неизвестно.", "market": "Кратко опиши текущее состояние рынка по данным.",
                        "wallet": "Опиши поведение кошелька: позиции, результат, что нельзя утверждать.",
                        "social": "Что обсуждают в X: темы, тональность, на что указывают данные.",
                        "risk": "Объясни простыми словами, какие риски видны и что они значат.",
                        "compare": "Сравни токены по ликвидности, объёму, рискам. Не называй победителя без оснований."}[mode]
        mint = str(body.get("mint", "")).strip()
        if mint and not re.fullmatch(_MINT_RE, mint):
            raise ValueError("Некорректный mint")
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    facts, sources, err = await _ai_facts(uid, mode, body)
    if err:
        return web.json_response({"error": err, "mode": mode, "sources": sources}, status=200)
    safe = json.loads(json.dumps(facts, default=str))
    if not llm.enabled():
        return web.json_response({"answer": "", "mode": mode, "error": "LLM не подключён: задай CHEAPDEV_API_KEY. Ниже собранные факты.",
                                  "facts": safe, "sources": sources, "generated_at": facts["generated_at"]})
    try:
        answer = await llm.chat(http, ops.ai_messages(question, facts), max_tokens=700)
    except llm.LLMError as exc:
        return web.json_response({"answer": "", "mode": mode, "error": str(exc), "facts": safe, "sources": sources})
    db.audit(str(uid), "ai_query", mode + ": " + question[:100])
    return web.json_response({"answer": answer, "mode": mode, "sources": sources, "generated_at": facts["generated_at"]})


# ---------------------------------------------------------------- X TRANSLATOR
import x_translator as xt
import token_intel

X_BEARER = lambda: os.getenv("X_BEARER_TOKEN", "").strip()
X_POLL_SEC = max(60, int(os.getenv("X_POLL_SEC", "300")))
X_MAX_ANALYZE_PER_POLL = max(1, int(os.getenv("X_MAX_ANALYZE_PER_POLL", "15")))  # потолок расхода LLM за один проход
X_API = "https://api.x.com/2"
_X_CACHE = xt.TTLCache(3600, 300)
_X_INFLIGHT: set = set()
_X_STATE: dict = {"last_poll": None, "last_error": None, "rate_until": 0.0}


def x_settings(uid) -> dict:
    s = db.kv_get(f"x_settings:{uid}", {}) or {}
    return {"notify": bool(s.get("notify", True)), "only_important": bool(s.get("only_important", True))}


def x_enrich(uid, text: str, ex: dict, handle: str = "") -> dict:
    """Сопоставление с существующими модулями: Smart Money, сканер, девы. Новых баз не заводит."""
    wallets = wallets_of(uid)
    low = text.lower()
    smart = []
    for addr, label in wallets.items():
        if addr in text:
            smart.append({"address": addr, "label": label, "why": "адрес есть в посте"})
        elif label and len(str(label)) >= 3 and (str(label).lower() in low or (handle and str(label).lower().lstrip("@") == handle.lower())):
            smart.append({"address": addr, "label": label, "why": "имя кошелька совпало с текстом/автором"})
    con = db.db()
    tokens, devs = [], []
    for c in ex["contracts"]:
        m = c["value"]
        row = con.execute("SELECT symbol, verdict, reason, liquidity, fdv_usd FROM scan_feed WHERE mint=?", (m,)).fetchone()
        tokens.append({"mint": m, "scanner": dict(row) if row else None})
        for r in con.execute("SELECT creator, outcome FROM dev_tokens WHERE mint=?", (m,)):
            n = con.execute("SELECT COUNT(*) c, SUM(outcome='RUG') rugs FROM dev_tokens WHERE creator=?", (r["creator"],)).fetchone()
            devs.append({"creator": r["creator"], "mint": m, "tokens": n["c"], "rugs": n["rugs"] or 0, "outcome": r["outcome"]})
        if m in wallets and not any(s["address"] == m for s in smart):
            smart.append({"address": m, "label": wallets[m], "why": "адрес есть в посте"})
    for t in ex["tickers"]:
        row = con.execute("SELECT mint, symbol, verdict FROM scan_feed WHERE upper(symbol)=? ORDER BY rowid DESC LIMIT 3", (t["value"][1:],)).fetchall()
        if row:
            tokens.append({"ticker": t["value"], "scanner_matches": [dict(r) for r in row]})
    return {"smart_money": smart, "tokens": tokens, "devs": devs}


async def x_analyze(text: str, mode: str = "explain", target: str = "ru") -> dict:
    """Перевод и анализ: кеш по хешу текста, ошибки LLM без падения."""
    if not llm.enabled():
        raise ValueError("ИИ не подключён: задай CHEAPDEV_API_KEY в Variables")
    key = xt.cache_key(text, mode, target)
    hit = _X_CACHE.get(key)
    if hit:
        return {**hit, "cached": True}
    try:
        raw = await asyncio.wait_for(llm.chat(http, xt.build_messages(text, mode, target), max_tokens=1800), timeout=75)
    except asyncio.TimeoutError:
        raise ValueError("ИИ не ответил вовремя, повтори позже")
    except llm.LLMError as exc:
        raise ValueError(str(exc))
    res = xt.normalize_result(raw)
    _X_CACHE.put(key, res)
    return {**res, "cached": False}


def x_store(uid, text, res, ex, enr, source, handle=None, tweet_id=None, url=None, saved=0, kind="post") -> int | None:
    full = {**res, "extracted": ex, "matches": enr}
    full["important"] = xt.important(full)
    with db._lock:
        cur = db.db().execute(
            "INSERT OR IGNORE INTO x_posts (uid,handle,tweet_id,url,original,translation,lang,sentiment,confidence,result,saved,source,created_at,kind) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (str(uid), handle, tweet_id, url, text, res["translation"], res["lang"], res["sentiment"], res["confidence"],
             json.dumps(full, ensure_ascii=False), saved, source, db.now(), kind))
    return cur.lastrowid if cur.rowcount else None


def x_row(r) -> dict:
    d = json.loads(r["result"])
    return {"id": r["id"], "handle": r["handle"], "tweet_id": r["tweet_id"], "url": r["url"], "original": r["original"],
            "saved": bool(r["saved"]), "source": r["source"], "created_at": r["created_at"], "kind": r["kind"], **d}


async def x_fetch_oembed(handle: str, tid: str) -> tuple[str, str]:
    url = f"https://x.com/{handle}/status/{tid}"
    try:
        async with http.get("https://publish.twitter.com/oembed", params={"url": url, "omit_script": "1", "dnt": "1"},
                            timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status in (403, 404):
                raise ValueError("Пост недоступен: удалён, закрыт или X не отдаёт его публично. Вставь текст вручную.")
            if r.status >= 400:
                raise ValueError(f"X oEmbed ответил {r.status}. Вставь текст вручную.")
            data = await r.json(content_type=None)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        raise ValueError("Не удалось получить пост по ссылке (сеть). Вставь текст вручную.")
    text = xt.oembed_to_text(data)
    if not text:
        raise ValueError("Из ссылки не удалось извлечь текст. Вставь текст вручную.")
    return text, url


_X_RL: dict = {}


def x_rate_limited(uid, limit: int = 20, window: int = 60) -> bool:
    """Не больше `limit` запросов перевода в минуту на пользователя: защита от расхода токенов LLM."""
    now = time.time()
    q = [t for t in _X_RL.get(str(uid), []) if now - t < window]
    if len(q) >= limit:
        _X_RL[str(uid)] = q
        return True
    q.append(now)
    _X_RL[str(uid)] = q
    return False


async def x_fetch_thread_api(handle: str, tid: str) -> list[str]:
    """Тред автора через X API (нужен X_BEARER_TOKEN и тариф с recent search). Без доступа бросает понятную ошибку."""
    d = await x_api_get(f"/tweets/{tid}", {"tweet.fields": "conversation_id,author_id,created_at"})
    t0 = d.get("data") or {}
    conv = t0.get("conversation_id") or tid
    res = await x_api_get("/tweets/search/recent", {"query": f"conversation_id:{conv} from:{handle}", "max_results": 100,
                                                      "tweet.fields": "created_at,conversation_id"})
    items = {str(t["id"]): t for t in (res.get("data") or [])}
    if t0.get("id"):
        items[str(t0["id"])] = t0
    ordered = sorted(items.values(), key=lambda t: int(t["id"]))
    parts = [t.get("text", "").strip() for t in ordered if t.get("text")]
    if not parts:
        raise ValueError("Тред не найден через X API. Вставь посты вручную.")
    return parts


async def x_translate_thread(uid, raw: str, target: str, handle, tid, url, save: bool) -> web.Response:
    """Перевод треда одним запросом к LLM: сохраняется структура (номер поста → перевод)."""
    if not llm.enabled():
        raise ValueError("ИИ не подключён: задай CHEAPDEV_API_KEY в Variables")
    parts = None
    if tid and handle and X_BEARER():
        try:
            parts = [xt.clean_input(p) for p in await x_fetch_thread_api(handle, tid)]
        except ValueError as exc:
            log.warning("x thread api: %s", exc)
            parts = None
    if not parts:
        parts = xt.split_thread(raw)
    if len(parts) > xt.MAX_THREAD_PARTS:
        parts = parts[:xt.MAX_THREAD_PARTS]
    if sum(len(p) for p in parts) > xt.MAX_TEXT:
        raise ValueError(f"Тред длиннее {xt.MAX_TEXT} символов: сократи его")
    key = xt.cache_key("\n\x00".join(parts), "thread", target)
    hit = _X_CACHE.get(key)
    cached = bool(hit)
    if not hit:
        try:
            raw_ans = await asyncio.wait_for(llm.chat(http, xt.build_thread_messages(parts, target), max_tokens=3500), timeout=90)
        except asyncio.TimeoutError:
            raise ValueError("ИИ не ответил вовремя, повтори позже")
        except llm.LLMError as exc:
            raise ValueError(str(exc))
        hit = xt.normalize_thread(raw_ans, len(parts))
        _X_CACHE.put(key, hit)
    full_text = "\n\n".join(parts)
    ex = xt.extract_all(full_text)
    enr = x_enrich(uid, full_text, ex, handle or "")
    res = {**hit, "translation": "\n\n".join(hit["parts"]), "explanation": "",
           "sentiment_reason": "", "projects": [], "ai_events": [], "slang": [], "thread": True,
           "originals": parts}
    pid = x_store(uid, full_text, res, ex, enr, "manual", handle, tid, url, saved=1 if save else 0, kind="thread")
    return web.json_response({**res, "id": pid, "original": full_text, "url": url, "handle": handle, "extracted": ex, "matches": enr,
                              "saved": save, "mode": "thread", "target": target, "cached": cached})


async def api_x_translate(request: web.Request) -> web.Response:
    uid = request.get("uid")
    guard = None
    try:
        body = await request.json()
        raw = xt.clean_input(str(body.get("text", "")))
        handle = tid = url = None
        st = xt.parse_status_url(raw)
        if st:
            handle, tid = st
            raw, url = await x_fetch_oembed(handle, tid)
            raw = xt.clean_input(raw)
        mode = str(body.get("mode") or "explain")
        target = str(body.get("target") or "ru")
        if mode not in xt.MODES + ("thread",) or target not in xt.TARGETS:
            raise ValueError("Неизвестный режим или язык перевода")
        if x_rate_limited(uid):
            return web.json_response({"error": "Слишком много запросов перевода: подожди минуту"}, status=429)
        guard = (str(uid), xt.cache_key(raw, mode, target))
        if guard in _X_INFLIGHT:
            raise ValueError("Этот пост уже обрабатывается, подожди секунду")
        _X_INFLIGHT.add(guard)
        if mode == "thread":
            return await x_translate_thread(uid, raw, target, handle, tid, url, bool(body.get("save")))
        res = await x_analyze(raw, mode, target)
        ex = xt.extract_all(raw)
        enr = x_enrich(uid, raw, ex, handle or "")
        pid = x_store(uid, raw, res, ex, enr, "manual", handle, tid, url, saved=1 if body.get("save") else 0)
        if pid is None and tid:
            row = db.db().execute("SELECT id FROM x_posts WHERE uid=? AND tweet_id=?", (str(uid), tid)).fetchone()
            pid = row["id"] if row else None
        out = {**res, "id": pid, "original": raw, "url": url, "handle": handle, "extracted": ex, "matches": enr, "saved": bool(body.get("save")),
               "mode": mode, "target": target}
        return web.json_response(out)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception:
        log.exception("api_x_translate")
        return web.json_response({"error": "Сервис перевода временно недоступен"}, status=502)
    finally:
        if guard:
            _X_INFLIGHT.discard(guard)


def x_status(uid) -> dict:
    n = db.db().execute("SELECT COUNT(*) FROM x_accounts WHERE uid=?", (str(uid),)).fetchone()[0]
    return {"llm": llm.enabled(), "x_api": bool(X_BEARER()), "accounts": n, "poll_sec": X_POLL_SEC,
            "last_poll": _X_STATE["last_poll"], "last_error": _X_STATE["last_error"],
            "rate_limited": _X_STATE["rate_until"] > time.time()}


async def api_x_state(request: web.Request) -> web.Response:
    uid = str(request.get("uid"))
    con = db.db()
    q = request.query
    where, args = ["uid=?"], [uid]
    if q.get("handle"):
        where.append("lower(handle)=?"); args.append(q["handle"].lstrip("@").lower())
    if q.get("sentiment") in xt.SENTIMENTS:
        where.append("sentiment=?"); args.append(q["sentiment"])
    if q.get("token"):
        where.append("result LIKE ?"); args.append("%" + q["token"].replace("%", "").replace("_", "") + "%")
    if q.get("category") in xt.CATEGORIES:
        where.append("lower(handle) IN (SELECT lower(handle) FROM x_accounts WHERE uid=? AND category=?)"); args += [uid, q["category"]]
    if q.get("kind") in ("post", "thread"):
        where.append("kind=?"); args.append(q["kind"])
    if q.get("q"):
        needle = "%" + q["q"][:80].replace("%", "").replace("_", "") + "%"
        where.append("(original LIKE ? OR translation LIKE ?)"); args += [needle, needle]
    sql = f"SELECT * FROM x_posts WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT 60"
    posts = [x_row(r) for r in con.execute(sql, args)]
    saved = [x_row(r) for r in con.execute("SELECT * FROM x_posts WHERE uid=? AND saved=1 ORDER BY id DESC LIMIT 100", (uid,))]
    accounts = [dict(r) for r in con.execute("SELECT handle, since_id, added_at, last_error, category, notify FROM x_accounts WHERE uid=? ORDER BY added_at", (uid,))]
    cats = {a["handle"].lower(): a["category"] for a in accounts}
    for p in posts + saved:
        p["category"] = cats.get(str(p.get("handle") or "").lower())
    signals = [p for p in (x_row(r) for r in con.execute("SELECT * FROM x_posts WHERE uid=? ORDER BY id DESC LIMIT 200", (uid,))) if p.get("important")][:40]
    return web.json_response({"status": x_status(uid), "settings": x_settings(uid), "history": posts, "saved": saved,
                              "accounts": accounts, "signals": signals})


async def api_x_accounts(request: web.Request) -> web.Response:
    uid = str(request.get("uid"))
    try:
        body = await request.json()
        handle = str(body.get("handle", "")).strip().lstrip("@")
        if not re.fullmatch(r"[A-Za-z0-9_]{1,15}", handle):
            raise ValueError("Некорректное имя аккаунта X")
        with db._lock:
            cat = str(body.get("category") or "custom")
            if cat not in xt.CATEGORIES:
                raise ValueError("Неизвестная категория аккаунта")
            if body.get("action") == "remove":
                db.db().execute("DELETE FROM x_accounts WHERE uid=? AND lower(handle)=?", (uid, handle.lower()))
            elif body.get("action") == "update":
                sets, args = [], []
                if "category" in body:
                    sets.append("category=?"); args.append(cat)
                if "notify" in body:
                    sets.append("notify=?"); args.append(1 if body["notify"] else 0)
                if not sets:
                    raise ValueError("Нечего менять")
                cur = db.db().execute(f"UPDATE x_accounts SET {', '.join(sets)} WHERE uid=? AND lower(handle)=?", (*args, uid, handle.lower()))
                if not cur.rowcount:
                    raise ValueError("Аккаунт не найден")
            else:
                if db.db().execute("SELECT COUNT(*) FROM x_accounts WHERE uid=?", (uid,)).fetchone()[0] >= 25:
                    raise ValueError("Максимум 25 аккаунтов")
                db.db().execute("INSERT OR IGNORE INTO x_accounts (uid,handle,added_at,category,notify) VALUES (?,?,?,?,?)",
                                (uid, handle, db.now(), cat, 1 if body.get("notify", True) else 0))
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return await api_x_state(request)


async def api_x_save(request: web.Request) -> web.Response:
    uid = str(request.get("uid"))
    try:
        body = await request.json()
        pid = int(body.get("id"))
    except (TypeError, ValueError):
        return web.json_response({"error": "Некорректный id"}, status=400)
    with db._lock:
        cur = db.db().execute("UPDATE x_posts SET saved=? WHERE id=? AND uid=?", (1 if body.get("saved", True) else 0, pid, uid))
    if not cur.rowcount:
        return web.json_response({"error": "Пост не найден"}, status=404)
    return web.json_response({"ok": True})


async def api_x_settings(request: web.Request) -> web.Response:
    uid = str(request.get("uid"))
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "Некорректный запрос"}, status=400)
    cur = x_settings(uid)
    for k in ("notify", "only_important"):
        if k in body:
            cur[k] = bool(body[k])
    db.kv_set(f"x_settings:{uid}", cur)
    return web.json_response({"settings": cur})


async def x_api_get(path: str, params: dict | None = None) -> dict:
    tok = X_BEARER()
    if not tok:
        raise ValueError("Не задан X_BEARER_TOKEN: мониторинг аккаунтов требует официальный X API")
    try:
        async with http.get(f"{X_API}{path}", params=params, headers={"Authorization": f"Bearer {tok}"},
                            timeout=aiohttp.ClientTimeout(total=20)) as r:
            if r.status == 429:
                reset = int(r.headers.get("x-rate-limit-reset", "0") or 0)
                _X_STATE["rate_until"] = max(reset, time.time() + 300)
                raise ValueError("Лимит X API (429): жду следующего окна")
            if r.status in (401, 403):
                raise ValueError(f"X API отказал ({r.status}): проверь X_BEARER_TOKEN и тариф доступа")
            if r.status >= 400:
                raise ValueError(f"X API ответил {r.status}")
            return await r.json(content_type=None)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        raise ValueError("X API недоступен (сеть или таймаут)")


async def x_poll_once(only_uid=None) -> dict:
    """Один проход мониторинга. Возвращает счётчики; ошибки источника пишутся в x_accounts.last_error."""
    if not X_BEARER():
        _X_STATE["last_error"] = "Не задан X_BEARER_TOKEN"
        raise ValueError("Не задан X_BEARER_TOKEN: мониторинг аккаунтов требует официальный X API")
    if _X_STATE["rate_until"] > time.time():
        raise ValueError("Лимит X API: повтори после " + datetime.fromtimestamp(_X_STATE["rate_until"]).strftime("%H:%M"))
    con = db.db()
    rows = con.execute("SELECT * FROM x_accounts" + (" WHERE uid=?" if only_uid else ""), (str(only_uid),) if only_uid else ()).fetchall()
    fetched: dict = {}
    new = analyzed = errors = 0
    for acc in rows:
        h = acc["handle"]
        try:
            if h.lower() not in fetched:
                fetched[h.lower()] = {}
            uid_x = acc["user_id"]
            if not uid_x:
                d = await x_api_get(f"/users/by/username/{h}")
                if not d.get("data"):
                    raise ValueError("Аккаунт не найден или закрыт")
                uid_x = d["data"]["id"]
                with db._lock:
                    con.execute("UPDATE x_accounts SET user_id=? WHERE uid=? AND handle=?", (uid_x, acc["uid"], h))
            p = {"max_results": 10, "exclude": "retweets,replies", "tweet.fields": "created_at,lang"}
            if acc["since_id"]:
                p["since_id"] = acc["since_id"]
            d = await x_api_get(f"/users/{uid_x}/tweets", p)
            tweets = sorted(d.get("data") or [], key=lambda t: int(t["id"]))
            first_run = not acc["since_id"]
            if first_run:
                tweets = tweets[-5:]
            done_tweets = []
            for tw in tweets:
                if analyzed >= X_MAX_ANALYZE_PER_POLL:
                    break
                done_tweets.append(tw)
                text = tw.get("text", "").strip()
                if not text or len(text) > xt.MAX_TEXT:
                    continue
                url = f"https://x.com/{h}/status/{tw['id']}"
                try:
                    res = await x_analyze(text)
                except ValueError as exc:
                    raise ValueError(f"пост получен, но анализ не удался: {exc}")
                ex = xt.extract_all(text)
                enr = x_enrich(acc["uid"], text, ex, h)
                pid = x_store(acc["uid"], text, res, ex, enr, "monitor", h, tw["id"], url)
                analyzed += 1
                if pid:
                    new += 1
                    full = {**res, "extracted": ex}
                    st = x_settings(acc["uid"])
                    if not first_run and st["notify"] and acc["notify"] and (xt.important(full) or not st["only_important"]):
                        await broadcast(f"X @{h} [{acc['category']}] | {res['sentiment']} ({res['confidence']}%)\n{res['translation'][:700]}\n{url}", to=[int(acc["uid"]) if str(acc["uid"]).isdigit() else OWNER_CHAT_ID])
            if done_tweets:
                with db._lock:
                    con.execute("UPDATE x_accounts SET since_id=?, last_error=NULL WHERE uid=? AND handle=?", (str(done_tweets[-1]["id"]), acc["uid"], h))
            elif first_run and not tweets and d.get("meta", {}).get("newest_id"):
                with db._lock:
                    con.execute("UPDATE x_accounts SET since_id=?, last_error=NULL WHERE uid=? AND handle=?", (d["meta"]["newest_id"], acc["uid"], h))
            else:
                with db._lock:
                    con.execute("UPDATE x_accounts SET last_error=NULL WHERE uid=? AND handle=?", (acc["uid"], h))
        except ValueError as exc:
            errors += 1
            with db._lock:
                con.execute("UPDATE x_accounts SET last_error=? WHERE uid=? AND handle=?", (str(exc)[:200], acc["uid"], h))
            if "429" in str(exc):
                break
    _X_STATE["last_poll"] = db.now()
    _X_STATE["last_error"] = None if not errors else f"ошибок по аккаунтам: {errors}"
    DQ.beat("x_monitor_loop")
    return {"new": new, "analyzed": analyzed, "errors": errors, "accounts": len(rows)}


async def api_x_fetch(request: web.Request) -> web.Response:
    uid = str(request.get("uid"))
    try:
        r = await x_poll_once(uid)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception:
        log.exception("api_x_fetch")
        return web.json_response({"error": "Ошибка мониторинга X"}, status=502)
    return web.json_response(r)


async def x_monitor_loop() -> None:
    DQ.expect_beat("x_monitor_loop", X_POLL_SEC * 4 + 300)
    while True:
        if X_BEARER() and db.db().execute("SELECT 1 FROM x_accounts LIMIT 1").fetchone():
            try:
                await x_poll_once()
            except ValueError as exc:
                _X_STATE["last_error"] = str(exc)
                log.warning("x_monitor: %s", exc)
        await asyncio.sleep(X_POLL_SEC)



# ---------------------------------------------------------------- ADVANCED ALERT RULES
import alert_rules as ar_


def alert_ctx_for_user(uid: Any, rows: list[dict]) -> dict[str, dict]:
    """Метрики токенов для правил пользователя: сканер + его кошельки Smart Money + его история X. Пустое = None (неизвестно)."""
    con = db.db()
    cutoff30 = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    wl = set(wallets_of(uid))
    smart: dict[str, set] = {}
    if wl:
        for r in con.execute("SELECT wallet, mint FROM smart_events WHERE side='buy' AND ts>=?", (cutoff30,)):
            if r["wallet"] in wl:
                smart.setdefault(r["mint"], set()).add(r["wallet"])
    cutoff24 = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    xm: dict[str, dict] = {}
    for r in con.execute("SELECT result, sentiment FROM x_posts WHERE uid=? AND created_at>=?", (str(uid), cutoff24)):
        try:
            contracts = {c["value"] for c in (json.loads(r["result"]).get("extracted") or {}).get("contracts", [])}
        except Exception:
            continue
        for m in contracts:
            d = xm.setdefault(m, {"n": 0, "bull": 0, "bear": 0})
            d["n"] += 1
            d["bull"] += r["sentiment"] == "BULLISH"
            d["bear"] += r["sentiment"] == "BEARISH"
    out = {}
    for r in rows:
        m = r["mint"]
        x = xm.get(m)
        out[m] = {"fdv_usd": r.get("fdv_usd"), "liquidity": r.get("liquidity"), "volume_5m": r.get("volume_5m"),
                  "buys_5m": r.get("buys_5m"), "sells_5m": r.get("sells_5m"), "buy_sell_ratio": r.get("buy_sell_ratio"),
                  "age_minutes": r.get("age_minutes"), "gem_score": r.get("gem_score"), "anti_rug_status": r.get("anti_rug_status"),
                  "smart_wallets_30m": len(smart.get(m, ())) if wl else None,
                  "x_mentions_24h": x["n"] if x else 0, "x_bullish_24h": x["bull"] if x else 0, "x_bearish_24h": x["bear"] if x else 0}
    return out


def alert_rules_allowed(uid: Any) -> bool:
    return is_owner(uid) or bool(subscriptions.subscription_payload(db.db(), uid, False).get("advanced_alerts"))


async def alert_rules_run_once() -> int:
    """Один проход: все включённые правила по свежим токенам сканера. Возвращает число срабатываний."""
    con = db.db()
    rules = [ar_.row_to_rule(r) for r in con.execute("SELECT * FROM alert_rules WHERE enabled=1")]
    if not rules:
        return 0
    rows = [r for r in scan_feed_payload(300) if r["verdict"] != "REJECTED"]
    by_uid: dict = {}
    fired = 0
    for rule in rules:
        if not alert_rules_allowed(rule["uid"]):
            continue
        ctxs = by_uid.get(rule["uid"])
        if ctxs is None:
            ctxs = by_uid[rule["uid"]] = alert_ctx_for_user(rule["uid"], rows)
        for row in rows:
            ctx = ctxs[row["mint"]]
            ok, reasons = ar_.evaluate(rule, ctx)
            if not ok:
                continue
            can, _why = ar_.can_fire(con, rule, row["mint"])
            if not can:
                continue
            with db._lock:
                eid = ar_.record_event(con, rule, row["mint"], row.get("symbol") or "", reasons, ctx)
            fired += 1
            if rule["telegram"] and str(rule["uid"]).lstrip("-").isdigit():
                try:
                    await broadcast(ar_.format_message(rule, row.get("symbol") or "", row["mint"], reasons, ctx), to=[int(rule["uid"])])
                    with db._lock:
                        con.execute("UPDATE alert_rule_events SET delivered=1 WHERE id=?", (eid,))
                except Exception:
                    log.exception("alert rule delivery")
    return fired


async def alert_rules_loop() -> None:
    DQ.expect_beat("alert_rules_loop", 600)
    while True:
        try:
            await alert_rules_run_once()
        except Exception:
            log.exception("alert_rules_loop")
        DQ.beat("alert_rules_loop")
        await asyncio.sleep(60)


def alert_rules_payload(uid: Any) -> dict:
    con = db.db()
    rules = [ar_.row_to_rule(r) for r in con.execute("SELECT * FROM alert_rules WHERE uid=? ORDER BY id", (str(uid),))]
    events = [{**dict(r), "reasons": json.loads(r["reasons"])} for r in con.execute(
        "SELECT e.id, e.rule_id, e.mint, e.symbol, e.ts, e.reasons, e.delivered, r.name FROM alert_rule_events e "
        "LEFT JOIN alert_rules r ON r.id=e.rule_id WHERE e.uid=? ORDER BY e.id DESC LIMIT 60", (str(uid),))]
    return {"allowed": alert_rules_allowed(uid), "rules": rules, "events": events, "templates": ar_.TEMPLATES,
            "fields": {k: {"label": v[0], "type": v[1], "source": v[2]} for k, v in ar_.FIELDS.items()},
            "limits": {"rules": ar_.MAX_RULES_PER_USER, "conditions": ar_.MAX_CONDITIONS}}


async def api_alert_rules(request: web.Request) -> web.Response:
    uid = str(request.get("uid"))
    if request.method == "GET":
        return web.json_response(alert_rules_payload(uid))
    if not alert_rules_allowed(uid):
        return web.json_response({"error": "Advanced Alerts доступны на тарифе Pro и выше"}, status=403)
    try:
        body = await request.json()
        action = str(body.get("action", ""))
        con = db.db()
        if action in ("create", "update"):
            clean = ar_.validate_rule(body)
            now = db.now()
            with db._lock:
                if action == "create":
                    if con.execute("SELECT COUNT(*) FROM alert_rules WHERE uid=?", (uid,)).fetchone()[0] >= ar_.MAX_RULES_PER_USER:
                        raise ValueError(f"Максимум {ar_.MAX_RULES_PER_USER} правил")
                    con.execute("INSERT INTO alert_rules (uid,name,logic,conditions,cooldown_min,max_per_hour,telegram,enabled,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                                (uid, clean["name"], clean["logic"], json.dumps(clean["conditions"]), clean["cooldown_min"], clean["max_per_hour"],
                                 int(clean["telegram"]), int(clean["enabled"]), now, now))
                else:
                    cur = con.execute("UPDATE alert_rules SET name=?,logic=?,conditions=?,cooldown_min=?,max_per_hour=?,telegram=?,enabled=?,updated_at=? WHERE id=? AND uid=?",
                                      (clean["name"], clean["logic"], json.dumps(clean["conditions"]), clean["cooldown_min"], clean["max_per_hour"],
                                       int(clean["telegram"]), int(clean["enabled"]), now, int(body.get("id", 0)), uid))
                    if not cur.rowcount:
                        raise ValueError("Правило не найдено")
        elif action in ("delete", "toggle"):
            rid = int(body.get("id", 0))
            with db._lock:
                if action == "delete":
                    cur = con.execute("DELETE FROM alert_rules WHERE id=? AND uid=?", (rid, uid))
                    con.execute("DELETE FROM alert_rule_events WHERE rule_id=? AND uid=?", (rid, uid))
                else:
                    cur = con.execute("UPDATE alert_rules SET enabled=?, updated_at=? WHERE id=? AND uid=?", (int(bool(body.get("enabled"))), db.now(), rid, uid))
            if not cur.rowcount:
                raise ValueError("Правило не найдено")
        elif action == "test":
            clean = ar_.validate_rule({**body, "name": body.get("name") or "test"})
            rows = [r for r in scan_feed_payload(300) if r["verdict"] != "REJECTED"]
            ctxs = alert_ctx_for_user(uid, rows)
            hits = []
            for r in rows:
                ok, why = ar_.evaluate(clean, ctxs[r["mint"]])
                if ok:
                    hits.append({"mint": r["mint"], "symbol": r.get("symbol"), "reasons": why})
            return web.json_response({"tested": len(rows), "matches": len(hits), "hits": hits[:20],
                                      "note": "Проверка по токенам сканера за последние часы; уведомления не отправляются."})
        else:
            raise ValueError("Неизвестное действие")
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(alert_rules_payload(uid))



# ---------- Adaptive AI: предложения настроек с подтверждением (Runner / Classic) ----------
AI_SEL: dict[int, set] = {}  # выбранные параметры предложения (по умолчанию все)
AI_LABEL = {"runner": "🔥 Runner", "classic": "💎 Classic"}

def ai_target_uid(mode: str) -> str:
    """Чьи настройки меняет режим: профиль владельца с таким режимом (degen=runner), иначе сам владелец."""
    want = "degen" if mode == "runner" else "classic"
    for pid, p in PROFILES.items():
        if p.get("mode") == want:
            return pid
    return str(OWNER_CHAT_ID)

def ai_settings(uid: Any) -> dict:
    return {k: uset(uid, k) for k in adaptive_ai.ALLOWED_KEYS if k in SETTING_SPECS}

def ai_closed_trades() -> list[dict]:
    """Реальные закрытые сделки (Paper/TP/SL уже учтены в user_view), размеченные режимом получателя."""
    out = []
    for t in TRADES:
        for u in (t.get("u") or {}):
            st, pnl = user_view(t, u)
            if st == "closed":
                out.append({"mint": t.get("mint"), "pnl_pct": pnl, "mode": scan_cfg(u)["_MODE"]})
    return out

def ai_set_many(uid: Any, vals: dict) -> None:
    for k, v in vals.items():
        if is_owner(uid):
            globals()[k] = v
        else:
            USER_SETTINGS.setdefault(str(uid), {})[k] = v
    save_settings()

def ai_apply(pid: int, actor: Any, keys=None, overrides=None) -> dict:
    p = adaptive_ai.get_proposal(db.db(), pid)
    if not p:
        raise ValueError("Предложение не найдено")
    uid = ai_target_uid(p["mode"])
    with db._lock:
        res = adaptive_ai.apply_proposal(db.db(), pid, actor, lambda k: uset(uid, k), lambda v: ai_set_many(uid, v),
                                         SETTING_SPECS, keys, overrides)
    db.audit(str(actor), "ai_apply", f"{pid} ok={res['ok']}")
    return res

def ai_payload() -> dict:
    c = db.db()
    return {"stats": adaptive_ai.all_stats(c),
            "problem_tokens": {m: adaptive_ai.problem_tokens(c, m) for m in adaptive_ai.MODES},
            "proposals": adaptive_ai.list_proposals(c, None, 20),
            "history": adaptive_ai.history(c, None, 50),
            "settings": {m: ai_settings(ai_target_uid(m)) for m in adaptive_ai.MODES}}

def ai_result_text(res: dict, mode: str) -> str:
    if not res["ok"]:
        return (f"⚠️ Не применено: {html.escape(res['error'])}\nОткат: {'выполнен, настройки как были' if res['rolled_back'] else 'НЕ выполнен, проверьте настройки'}")
    lines = [f"✅ {AI_LABEL[mode]}: настройки применены"] + [f"• {k}: {res['before'][k]} → {res['after'][k]}" for k in res["after"]]
    return "\n".join(lines)

def ai_text(p: dict) -> str:
    sel = AI_SEL.setdefault(p["id"], set(p["changes"]))
    lines = [f"🤖 <b>Adaptive AI · {AI_LABEL[p['mode']]}</b> · предложение #{p['id']}", html.escape(p["rationale"])]
    if not p["changes"]:
        lines.append("\nИзменений не предлагается.")
    for i, (k, v) in enumerate(p["changes"].items()):
        lines.append(f"\n{'☑' if k in sel else '☐'} <b>{k}</b>: {v['current']} → <b>{v['suggested']}</b>{' (вручную)' if v.get('edited') else ''}\n   {html.escape(v['reason'])}")
    ev = p["evidence"]
    r = ev.get("realized") or {}
    lines.append(f"\nРеальные закрытые сделки режима: {r.get('closed', 0)}, средний итог {r.get('avg_pnl_pct')}%. Рост после отклонения — потенциал, не прибыль.")
    lines += ["• " + html.escape(n) for n in (ev.get("notes") or [])[:4]]
    lines.append("\nНичего не изменится, пока вы не нажмёте «Применить». Своё значение: /aiedit %d КЛЮЧ ЗНАЧЕНИЕ" % p["id"])
    return "\n".join(lines)[:3900]

def ai_keyboard(p: dict) -> InlineKeyboardMarkup:
    sel = AI_SEL.setdefault(p["id"], set(p["changes"]))
    rows = [[InlineKeyboardButton(text=("☑ " if k in sel else "☐ ") + k, callback_data=f"aiprop:{p['id']}:t:{i}")]
            for i, k in enumerate(p["changes"])]
    if p["changes"]:
        rows.append([InlineKeyboardButton(text="✅ Применить выбранное", callback_data=f"aiprop:{p['id']}:a")])
    rows.append([InlineKeyboardButton(text="❌ Отклонить", callback_data=f"aiprop:{p['id']}:r")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def _ai_mode_arg(text: str) -> str | None:
    parts = (text or "").split()
    return parts[1].lower() if len(parts) > 1 else None

@dp.message(Command("aiadvice"))
async def aiadvice_command(message: Message):
    if not is_owner(message.chat.id):
        return
    modes = [_ai_mode_arg(message.text)] if _ai_mode_arg(message.text) else list(adaptive_ai.MODES)
    for mode in modes:
        if mode not in adaptive_ai.MODES:
            await message.answer("Режим: runner или classic")
            return
        with db._lock:
            p = adaptive_ai.propose(db.db(), mode, ai_settings(ai_target_uid(mode)), ai_closed_trades(), SETTING_SPECS)
        p = adaptive_ai.get_proposal(db.db(), p["id"])
        await message.answer(ai_text(p), parse_mode="HTML", reply_markup=ai_keyboard(p))

@dp.message(Command("aiedit"))
async def aiedit_command(message: Message):
    if not is_owner(message.chat.id):
        return
    parts = (message.text or "").split()
    try:
        if len(parts) != 4:
            raise ValueError("Формат: /aiedit ID КЛЮЧ ЗНАЧЕНИЕ")
        pid, key, val = int(parts[1]), parts[2].upper(), parts[3]
        with db._lock:
            v = adaptive_ai.edit_value(db.db(), pid, key, val, message.chat.id, SETTING_SPECS)
    except (ValueError, TypeError) as exc:
        await message.answer(f"⚠️ {html.escape(str(exc))}")
        return
    p = adaptive_ai.get_proposal(db.db(), pid)
    await message.answer(f"✏️ {key} = {v} (проверено, ещё не применено)\n\n" + ai_text(p), parse_mode="HTML", reply_markup=ai_keyboard(p))

@dp.message(Command("aihistory"))
async def aihistory_command(message: Message):
    if not is_owner(message.chat.id):
        return
    rows = adaptive_ai.history(db.db(), _ai_mode_arg(message.text), 15)
    if not rows:
        await message.answer("История пуста")
        return
    await message.answer("<b>История изменений Adaptive AI</b>\n" + "\n".join(
        f"#{r['proposal_id']} {r['ts'][:16]} {r['mode']} <b>{r['action']}</b> {html.escape(json.dumps(r['before'] or {}))} → {html.escape(json.dumps(r['after'] or {}))}"
        for r in rows)[:3900], parse_mode="HTML")

@dp.message(Command("airollback"))
async def airollback_command(message: Message):
    if not is_owner(message.chat.id):
        return
    try:
        pid = int((message.text or "").split()[1])
        p = adaptive_ai.get_proposal(db.db(), pid)
        if not p:
            raise ValueError("Предложение не найдено")
        uid = ai_target_uid(p["mode"])
        with db._lock:
            res = adaptive_ai.rollback(db.db(), pid, message.chat.id, lambda k: uset(uid, k), lambda v: ai_set_many(uid, v))
    except (ValueError, IndexError) as exc:
        await message.answer(f"⚠️ {html.escape(str(exc) or 'Формат: /airollback ID')}")
        return
    await message.answer("↩️ Восстановлено: " + ", ".join(f"{k}={v}" for k, v in res["restored"].items()))

@dp.callback_query(F.data.startswith("aiprop:"))
async def aiprop_callback(query: CallbackQuery):
    uid = query.message.chat.id if query.message else 0
    if not is_owner(uid):
        await query.answer("Нет доступа", show_alert=True)
        return
    try:
        _, pid_s, act, *rest = (query.data or "").split(":")
        pid = int(pid_s)
        p = adaptive_ai.get_proposal(db.db(), pid)
        if not p or p["status"] != "PENDING":
            await query.answer("Предложение уже обработано", show_alert=True)
            return
        sel = AI_SEL.setdefault(pid, set(p["changes"]))
        if act == "t":
            k = list(p["changes"])[int(rest[0])]
            sel.symmetric_difference_update({k})
            await query.message.edit_text(ai_text(p), parse_mode="HTML", reply_markup=ai_keyboard(p))
            await query.answer()
        elif act == "r":
            with db._lock:
                adaptive_ai.reject_proposal(db.db(), pid, uid)
            await query.message.edit_text(f"❌ Предложение #{pid} отклонено. Настройки не менялись.")
            await query.answer("Отклонено")
        elif act == "a":
            res = ai_apply(pid, uid, keys=[k for k in p["changes"] if k in sel])
            await query.message.edit_text(ai_result_text(res, p["mode"]) + f"\nОткат: /airollback {pid}")
            await query.answer("Готово" if res["ok"] else "Ошибка")
    except (ValueError, IndexError) as exc:
        await query.answer(str(exc)[:150], show_alert=True)

async def api_adaptive_ai(request: web.Request) -> web.Response:
    """GET: статистика Runner/Classic за 20м/1ч/24ч, предложения, журнал. POST: propose|apply|reject|edit|rollback."""
    if not request.get("real_owner"):
        return web.json_response({"error": "forbidden"}, status=403)
    if request.method == "GET":
        return web.json_response(ai_payload())
    uid = request.get("uid")
    try:
        body = await request.json()
        action, pid = str(body.get("action", "")), body.get("id")
        if action == "propose":
            mode = str(body.get("mode", ""))
            if mode not in adaptive_ai.MODES:
                raise ValueError("Режим: runner или classic")
            with db._lock:
                p = adaptive_ai.propose(db.db(), mode, ai_settings(ai_target_uid(mode)), ai_closed_trades(), SETTING_SPECS)
        elif action == "apply":
            res = ai_apply(int(pid), uid, body.get("keys"), body.get("overrides") or {})
            pr = adaptive_ai.get_proposal(db.db(), int(pid))
            if bot and OWNER_CHAT_ID:
                try:
                    await bot.send_message(int(OWNER_CHAT_ID), ai_result_text(res, pr["mode"]))
                except Exception:
                    log.exception("ai apply notify")
            if not res["ok"]:
                return web.json_response({"error": res["error"], "rolled_back": res["rolled_back"], **ai_payload()}, status=409)
        elif action == "reject":
            with db._lock:
                adaptive_ai.reject_proposal(db.db(), int(pid), uid)
        elif action == "edit":
            with db._lock:
                adaptive_ai.edit_value(db.db(), int(pid), str(body.get("key", "")).upper(), body.get("value"), uid, SETTING_SPECS)
        elif action == "rollback":
            p = adaptive_ai.get_proposal(db.db(), int(pid))
            if not p:
                raise ValueError("Предложение не найдено")
            tu = ai_target_uid(p["mode"])
            with db._lock:
                adaptive_ai.rollback(db.db(), int(pid), uid, lambda k: uset(tu, k), lambda v: ai_set_many(tu, v))
        else:
            raise ValueError("Неизвестное действие")
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(ai_payload())

async def start_web() -> web.AppRunner:
    app = web.Application(middlewares=[auth_middleware], client_max_size=1024 * 1024)
    app.add_routes([
        web.get("/healthz", healthz),
        web.get("/", index),
        web.get("/api/state", api_state),
        web.get("/api/scanner/diagnostics", api_scanner_diagnostics),
        web.get("/api/adaptive", api_adaptive_ai),
        web.post("/api/adaptive", api_adaptive_ai),
        web.get("/api/i18n", api_i18n),
        web.post("/api/settings", api_settings),
        web.post("/api/preset", api_preset),
        web.post("/api/lang", api_lang),
        web.post("/api/axiom", api_axiom),
        web.post("/api/users", api_users),
        web.post("/api/subscription", api_subscription),
        web.post("/api/wallets", api_wallets),
        web.post("/api/watch", api_watch),
        web.post("/api/live", api_live),
        web.post("/api/blacklist", api_blacklist),
        web.get("/api/token", api_token),
        web.get("/api/home", api_home),
        web.get("/api/filters", api_filters),
        web.post("/api/filters/group", api_filters_group),
        web.get("/api/token/intel", api_token_intel),
        web.post("/api/token/brief", api_token_brief),
        web.get("/api/alert_rules", api_alert_rules),
        web.post("/api/alert_rules", api_alert_rules),
        web.get("/api/notify_profiles", api_notify_profiles),
        web.post("/api/notify_profiles", api_notify_profiles),
        web.get("/api/strategies", api_strategies),
        web.post("/api/strategies", api_strategies),
        web.get("/api/pnl", api_pnl),
        web.get("/api/smart", api_smart),
        web.get("/api/wallet/intel", api_wallet_intel),
        web.get("/api/integrations", api_integrations),
        web.get("/api/pnl/cards", api_pnl_cards),
        web.get("/api/pnl/card", api_pnl_card),
        web.post("/api/presets", api_presets),
        web.get("/api/settings_io", api_settings_io),
        web.post("/api/settings_io", api_settings_io),
        web.post("/api/paper", api_paper),
        web.get("/api/protocols", api_protocols),
        web.get("/api/portfolio", api_portfolio),
        web.get("/api/sellability", api_sellability),
        web.get("/api/profiles", api_profiles),
        web.post("/api/profiles", api_profiles),
        web.get("/api/admin", api_admin),
        web.post("/api/admin", api_admin),
        web.post("/api/ai", api_ai),
        web.post("/api/x/translate", api_x_translate),
        web.get("/api/x/state", api_x_state),
        web.post("/api/x/accounts", api_x_accounts),
        web.post("/api/x/save", api_x_save),
        web.post("/api/x/settings", api_x_settings),
        web.post("/api/x/fetch", api_x_fetch),
    ])
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    log.info("Mini App на порту %s", PORT)
    return runner

_BG_TASKS: set = set()

def supervised(name: str, factory) -> None:
    """Фоновая задача перезапускается с нарастающей паузой, если упала; ссылка хранится (нет GC)."""
    async def runner():
        delay = 5.0
        while True:
            started = time.monotonic()
            try:
                await factory()
                return  # штатное завершение (например, цикл отключён настройками)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Фоновая задача %s упала, перезапуск через %.0f с", name, delay)
            delay = 5.0 if time.monotonic() - started > 300 else min(120.0, delay * 2)
            await asyncio.sleep(delay)
    task = asyncio.create_task(runner(), name=name)
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)


_LOCK_FH = None

def acquire_instance_lock(data_dir: str) -> None:
    """SQLite + фоновые задачи рассчитаны на ОДИН экземпляр: второй процесс на том же томе не стартует."""
    global _LOCK_FH
    import fcntl
    os.makedirs(data_dir, mode=0o700, exist_ok=True)
    _LOCK_FH = open(os.path.join(data_dir, ".instance.lock"), "w")
    try:
        fcntl.flock(_LOCK_FH, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise RuntimeError(f"Другой экземпляр уже использует {data_dir}; запускай ровно одну реплику")
    _LOCK_FH.write(str(os.getpid())); _LOCK_FH.flush()


async def main():
    global bot, http
    if not BOT_TOKEN or not OWNER_CHAT_ID:
        raise RuntimeError("Заполни BOT_TOKEN и OWNER_CHAT_ID в .env")
    acquire_instance_lock(DATA_DIR)

    bot = TrBot(BOT_TOKEN)
    timeout = aiohttp.ClientTimeout(total=20)
    headers = {
        "Accept": "application/json;version=20230203",
        "User-Agent": "SolanaGemHunter/0.1",
    }
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        http = session
        log.info("База данных: %s", db.init(DATA_DIR))
        i18n.init()
        load_saved_settings()
        load_trades()
        paper_load()
        live_load()
        await start_web()
        if WEBAPP_URL.startswith("https://"):
            try:
                await bot.set_chat_menu_button(
                    chat_id=int(OWNER_CHAT_ID),
                    menu_button=MenuButtonWebApp(text="Панель", web_app=WebAppInfo(url=WEBAPP_URL)),
                )
            except Exception:
                log.exception("Не удалось задать кнопку меню")
        try:  # меню, которое открывается при вводе "/"
            await bot.set_my_commands([BotCommand(command=c, description=_cmd_desc(c, s, l)[0][:256]) for c, s, l in COMMANDS])
        except Exception:
            log.exception("Не удалось задать меню команд")
        await bot.delete_webhook(drop_pending_updates=True)
        for _n, _f in (("scan_loop", scan_loop), ("track_loop", track_loop), ("wallet_loop", wallet_loop),
                       ("backup_loop", backup_loop), ("report_loop", report_loop), ("flow_track_loop", flow_track_loop), ("x_monitor_loop", x_monitor_loop), ("alert_rules_loop", alert_rules_loop)):
            supervised(_n, _f)
        try:
            await dp.start_polling(bot, handle_signals=True)
        finally:
            for t in list(_BG_TASKS):
                t.cancel()
            try:
                db.backup(os.path.join(DATA_DIR, "backups"))  # финальная копия при остановке/деплое
            except Exception:
                log.exception("Финальный бэкап не удался")
            await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
