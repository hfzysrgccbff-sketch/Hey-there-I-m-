"""Единый язык бота и панели (ru/en). Перевод ru -> en по таблице подстрок i18n_en.json (та же, что в панели)."""
import json
import os
import re

import db

_PAIRS: list[list[str]] = []
_RE: list[tuple] = []
_CYR = "А-Яа-яЁё"
_UNITS = [(re.compile(r"(\d)\s?мин(?![А-Яа-яЁё])"), r"\1 min"), (re.compile(r"(\d)\s?м(?![А-Яа-яЁё])"), r"\1m"),
          (re.compile(r"(\d)\s?ч(?![А-Яа-яЁё])"), r"\1h"), (re.compile(r"(\d)\s?сек(?![А-Яа-яЁё])"), r"\1 s"),
          (re.compile(r"(\d)\s?с(?![А-Яа-яЁё])"), r"\1 s"), (re.compile(r"(\d)\s?д(?![А-Яа-яЁё])"), r"\1d")]
LANG = "ru"


def _load() -> None:
    if not _PAIRS:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "i18n_en.json"), encoding="utf-8") as f:
            web = json.load(f)
        from i18n_bot import BOT_PAIRS
        merged = [[k, v] for k, v in BOT_PAIRS.items()] + web
        merged.sort(key=lambda p: -len(p[0]))  # длинные фразы первыми, чтобы короткие не ломали их
        seen = set()
        for k, v in merged:
            if k not in seen:
                seen.add(k)
                _PAIRS.append([k, v])
        for ru, en in _PAIRS:
            a = f"(?<![{_CYR}])" if re.match(f"[{_CYR}]", ru[0]) else ""
            b = f"(?![{_CYR}])" if re.match(f"[{_CYR}]", ru[-1]) else ""
            _RE.append((re.compile(a + re.escape(ru) + b), en))


def init() -> None:
    global LANG
    LANG = "en" if db.kv_get("lang") == "en" else "ru"


def set_lang(lang: str) -> str:
    global LANG
    LANG = "en" if lang == "en" else "ru"
    db.kv_set("lang", LANG)
    return LANG


def tr(text):
    if LANG != "en" or not isinstance(text, str):
        return text
    _load()
    if not re.search(f"[{_CYR}]", text):
        return text
    for rx, en in _RE:
        text = rx.sub(lambda m, e=en: e, text)
    for rx, rep in _UNITS:
        text = rx.sub(rep, text)
    return text
