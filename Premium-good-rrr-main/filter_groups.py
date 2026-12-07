"""Группы фильтров Scanner, пояснения и готовые пресеты. Только метаданные: значения и проверка остаются в main.py."""

GROUPS = [
    ("market", "Market Data", ["MIN_MCAP_USD", "MAX_MCAP_USD"]),
    ("volume", "Volume & Activity", ["MIN_VOLUME_5M_USD", "MIN_TXNS_5M", "MIN_EARLY_SCORE", "MIN_UNIFIED_SCORE"]),
    ("buyers", "Buyers & Sellers", ["MIN_BUYERS_5M", "BLOCK_WASH", "BLOCK_SELL_RISK"]),
    ("liquidity", "Liquidity", ["MIN_LIQUIDITY_USD", "MIN_LP_LOCKED_PCT"]),
    ("holders", "Holder Distribution", ["MAX_TOP1_PCT", "MAX_TOP10_PCT", "BLOCK_BUNDLES"]),
    ("smart", "Smart Money", ["SMART_TRACK_TX", "SMART_MIN_USD", "COPY_SMART"]),
    ("dev", "Developer Activity", ["DEV_TRACK_TX", "DEV_TRACK_LAUNCHES", "EXIT_ON_DEV_SELL"]),
    ("security", "Security & RugCheck", ["RUGCHECK_REQUIRED", "MAX_RISK_SCORE", "BLOCK_AUTHORITIES", "BLOCK_DUPLICATES", "BLOCK_DUP_STRONG"]),
    ("social", "Social Activity", ["MIN_NARRATIVE_SCORE"]),
    ("age", "Token Age", ["MIN_AGE_MINUTES", "MAX_AGE_HOURS"]),
]

HELP = {
    "MIN_MCAP_USD": "Нижняя граница FDV. Отсекает микро-токены, где любая сделка двигает цену.",
    "MAX_MCAP_USD": "Верхняя граница FDV. Отсекает токены, которые уже выросли.",
    "MIN_VOLUME_5M_USD": "Минимальный объём торгов за 5 минут. Ниже порога токен считается неактивным.",
    "MIN_TXNS_5M": "Минимум сделок за 5 минут (покупки плюс продажи).",
    "MIN_EARLY_SCORE": "Минимальный Early score (0 отключает). Оценка ранней динамики.",
    "MIN_UNIFIED_SCORE": "Минимальный Unified Score (0 отключает). Токены с неизвестной оценкой не проходят.",
    "MIN_BUYERS_5M": "Минимум покупок за 5 минут. Это число покупок, а не уникальных кошельков.",
    "BLOCK_WASH": "Отсекать токены с признаками Wash Trading (накрутки объёма).",
    "BLOCK_SELL_RISK": "Отсекать токены с признаками невозможной продажи (honeypot).",
    "MIN_LIQUIDITY_USD": "Минимальная ликвидность пула в долларах. Чем ниже, тем выше проскальзывание.",
    "MIN_LP_LOCKED_PCT": "Минимальная доля залоченной ликвидности. 0 отключает; у bonding curve LP нет.",
    "MAX_TOP1_PCT": "Максимальная доля крупнейшего держателя, %.",
    "MAX_TOP10_PCT": "Максимальная доля десяти крупнейших держателей, %.",
    "BLOCK_BUNDLES": "Отсекать токены с бандлами и инсайдерами при запуске.",
    "SMART_TRACK_TX": "Алерты о покупках и продажах отслеживаемых Smart Money кошельков.",
    "SMART_MIN_USD": "Не слать алерт Smart Money, если сделка меньше этой суммы (0 = все).",
    "COPY_SMART": "Paper-вход вслед за покупкой умного кошелька. Реальных сделок не делает.",
    "DEV_TRACK_TX": "Слежка за транзакциями дев-кошельков.",
    "DEV_TRACK_LAUNCHES": "Слежка за запуском новых токенов известными девами.",
    "EXIT_ON_DEV_SELL": "Авто-выход из Paper-позиции при продаже дева.",
    "RUGCHECK_REQUIRED": "Требовать отчёт RugCheck. Без отчёта токен не проходит.",
    "MAX_RISK_SCORE": "Максимальный риск-скор RugCheck (0-100). Ниже значение, строже отбор.",
    "BLOCK_AUTHORITIES": "Отсекать токены с активными mint или freeze authority.",
    "BLOCK_DUPLICATES": "Отсекать копии известных токенов.",
    "BLOCK_DUP_STRONG": "Отсекать копии с совпадением картинки или соцсетей.",
    "MIN_NARRATIVE_SCORE": "Минимальный narrative score (0-100). Единственный социальный фильтр сканера на сегодня.",
    "MIN_AGE_MINUTES": "Минимальный возраст пары в минутах.",
    "MAX_AGE_HOURS": "Максимальный возраст пары в часах.",
}

# Пресеты меняют только перечисленные параметры. Остальное остаётся как у пользователя.
PRESETS = {
    "conservative": {
        "label": "Conservative", "note": "Старше пары, строгий Anti-Rug, много ликвидности.",
        "values": {"MIN_AGE_MINUTES": 30, "MAX_AGE_HOURS": 48, "MIN_LIQUIDITY_USD": 20000, "MIN_VOLUME_5M_USD": 3000,
                   "MIN_BUYERS_5M": 15, "RUGCHECK_REQUIRED": True, "MAX_RISK_SCORE": 40, "MAX_TOP1_PCT": 10,
                   "MAX_TOP10_PCT": 40, "MIN_LP_LOCKED_PCT": 80, "BLOCK_AUTHORITIES": True, "BLOCK_BUNDLES": True,
                   "BLOCK_WASH": True, "BLOCK_SELL_RISK": True}},
    "balanced": {
        "label": "Balanced", "note": "Средние пороги ликвидности, объёма и риска.",
        "values": {"MIN_AGE_MINUTES": 10, "MAX_AGE_HOURS": 24, "MIN_LIQUIDITY_USD": 8000, "MIN_VOLUME_5M_USD": 1500,
                   "MIN_BUYERS_5M": 8, "RUGCHECK_REQUIRED": True, "MAX_RISK_SCORE": 60, "MAX_TOP1_PCT": 15,
                   "MAX_TOP10_PCT": 55, "MIN_LP_LOCKED_PCT": 50, "BLOCK_AUTHORITIES": True, "BLOCK_BUNDLES": True,
                   "BLOCK_WASH": False, "BLOCK_SELL_RISK": True}},
    "aggressive": {
        "label": "Aggressive", "note": "Молодые пары, низкие пороги. Выше риск, больше сигналов.",
        "values": {"MIN_AGE_MINUTES": 0, "MAX_AGE_HOURS": 2, "MIN_LIQUIDITY_USD": 2000, "MIN_VOLUME_5M_USD": 500,
                   "MIN_BUYERS_5M": 4, "RUGCHECK_REQUIRED": False, "MAX_RISK_SCORE": 85, "MAX_TOP1_PCT": 30,
                   "MAX_TOP10_PCT": 75, "MIN_LP_LOCKED_PCT": 0, "BLOCK_AUTHORITIES": True, "BLOCK_BUNDLES": False,
                   "BLOCK_SELL_RISK": True}},
    "early_runners": {
        "label": "Early Runners", "note": "Пары до часа с быстрым ростом активности.",
        "values": {"MIN_AGE_MINUTES": 0, "MAX_AGE_HOURS": 1, "MIN_TXNS_5M": 20, "MIN_VOLUME_5M_USD": 2000,
                   "MIN_BUYERS_5M": 10, "MIN_EARLY_SCORE": 50, "MIN_LIQUIDITY_USD": 3000, "BLOCK_AUTHORITIES": True,
                   "BLOCK_SELL_RISK": True}},
    "smart_money": {
        "label": "Smart Money", "note": "Включает слежку за кошельками и алерты, не меняя пороги токенов.",
        "values": {"SMART_TRACK_TX": True, "SMART_MIN_USD": 500, "DEV_TRACK_TX": True, "DEV_TRACK_LAUNCHES": True}},
}


def group_of(key):
    for gid, _, keys in GROUPS:
        if key in keys:
            return gid
    return None


def diff(values, current):
    """Что изменит пресет: список {key, old, new} только для отличающихся значений."""
    return [{"key": k, "old": current.get(k), "new": v} for k, v in values.items() if current.get(k) != v]


def neutral_value(spec):
    """Значение параметра, при котором фильтр ничего не отсекает. spec = (type, lo, hi, label) из SETTING_SPECS."""
    t, lo, hi, label = spec
    if t == "bool":
        return False
    return hi if str(label).startswith(("Макс.", "Макс ")) else lo


def neutral_values(keys, specs):
    return {k: neutral_value(specs[k]) for k in keys}
