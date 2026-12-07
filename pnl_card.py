"""Мемная PnL-карточка Gem Hunter: оригинальные персонажи, неон и динамичные подписи."""
from __future__ import annotations
import io
import os
import random
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
BIG = os.path.join(HERE, "assets", "LilitaOne-Regular.ttf")
TXT = os.path.join(HERE, "assets", "OpenSans-Bold.ttf")
ART_DIR = os.path.join(HERE, "pnl_meme_art")
W, H = 1600, 900

# Уровни результата по пику PnL (%): у каждого свои палитра, декор, подписи, бейдж и набор персонажей.
TIERS = [
    # (ключ, нижняя граница %, бейдж)
    ("loss", float("-inf"), "REKT"),
    ("t0", 0, "WARM UP"),
    ("t100", 100, "2X CLUB"),
    ("t300", 300, "4X BANGER"),
    ("t500", 500, "6X BEAST"),
    ("t1000", 1000, "10X LEGEND"),
    ("t2000", 2000, "MOON MISSION"),
]

EDITIONS = {
    "Red Edition": (255, 70, 95), "Classic": (112, 255, 92),
    "Premium": (190, 90, 255), "Legendary": (255, 195, 55),
    "Mythic": (70, 220, 255), "Godlike": (255, 235, 170),
}

THEMES = {
    "loss":  dict(top=(34, 8, 17), bottom=(7, 3, 9), accent=(255, 74, 104), glow=(255, 30, 75), deco="fall"),
    "t0":    dict(top=(5, 42, 23), bottom=(2, 8, 12), accent=(112, 255, 92), glow=(30, 255, 75), deco="coins"),
    "t100":  dict(top=(4, 36, 48), bottom=(2, 8, 18), accent=(90, 235, 255), glow=(30, 200, 255), deco="chart"),
    "t300":  dict(top=(52, 36, 4), bottom=(14, 8, 2), accent=(255, 205, 70), glow=(255, 170, 20), deco="rays"),
    "t500":  dict(top=(40, 10, 62), bottom=(9, 3, 20), accent=(214, 140, 255), glow=(170, 60, 255), deco="stars"),
    "t1000": dict(top=(62, 10, 40), bottom=(18, 3, 12), accent=(255, 120, 190), glow=(255, 50, 150), deco="fire"),
    "t2000": dict(top=(16, 16, 56), bottom=(3, 3, 14), accent=(255, 240, 150), glow=(255, 200, 60), deco="nova"),
}

# Персонажи по уровням: каждый уровень берёт свои, чтобы карточки не повторялись.
ART_BY_RESULT = {
    "loss": ["wojak_tired.jpg", "degen_crash.jpg"],
    "t0": ["crypto_cat.jpg", "wojak_tired.jpg"],
    "t100": ["chad_trader.jpg", "crypto_cat.jpg"],
    "t300": ["chad_trader.jpg", "shiba_rocket.jpg"],
    "t500": ["shiba_rocket.jpg", "alien_moon.jpg"],
    "t1000": ["shiba_rocket.jpg", "alien_moon.jpg", "chad_trader.jpg"],
    "t2000": ["alien_moon.jpg", "shiba_rocket.jpg"],
}

LINES = {
    "loss": ["Ну что ж… рынок сегодня с характером", "Минус — это тоже опыт. Дорогой, бля", "Не паника. Просто рынок проверяет нервы",
             "Стоп-лосс — друг, а не враг", "Бывает. Следующий колл будет твой", "Красное — не приговор, а урок"],
    "t0": ["Пока скромно, но уже приятно", "Первые иксы пошли — не спугни", "Зелёное пошло, красавчик",
           "Разогрев пошёл, держим руку на пульсе", "Маленький плюс лучше большого минуса"],
    "t100": ["Двойной ап — это уже разговор", "Кажется, мы не зря сюда залетели", "Сидим спокойно и забираем своё",
             "Иксы пошли, не ссы", "Вот это уже по-взрослому"],
    "t300": ["Кто рано зашёл — тот красиво вышел", "Держи иксы, брат", "Ну это уже жирно, бля",
             "Золотой колл, вот как это делается", "Четыре икса — и ни слезы"],
    "t500": ["Это уже не колл, это ракета", "Шиб в космосе, мы тоже", "Пятикратный забег — респект",
             "Дегены ликуют, кошелёк улыбается", "Полёт нормальный, топливо — иксы"],
    "t1000": ["Десять иксов. Просто ради приличия", "Легенда чарта, запоминайте имя", "Мама, я в рынке",
              "Это уже не иксы, это квартира", "Похоже, дегенство окупилось"],
    "t2000": ["Это уже не иксы, это космос", "Лунная миссия выполнена", "Такое показывают внукам",
              "Рынок кланяется. Ты — легенда", "Двадцать иксов. Без комментариев"],
}


def _font(path: str, size: int):
    return ImageFont.truetype(path, size)


def _fit(draw, text: str, path: str, size: int, maxw: int, min_size: int = 24):
    while size > min_size and draw.textlength(text, font=_font(path, size)) > maxw:
        size -= 3
    return _font(path, max(size, min_size))


def _vertical_gradient(top, bottom):
    base = Image.new("RGB", (1, H))
    d = ImageDraw.Draw(base)
    for y in range(H):
        t = y / (H - 1)
        color = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        d.point((0, y), fill=color)
    return base.resize((W, H))


def _result_key(pct: float) -> str:
    key = "loss"
    for k, lo, _ in TIERS:
        if pct >= lo:
            key = k
    return key


def _badge(key: str) -> str:
    return next(b for k, _, b in TIERS if k == key)


def _decor(img, d, key: str, glow, accent, rng):
    """Декор фона под уровень: свой рисунок на каждый тип."""
    L = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(L)
    kind = THEMES[key]["deco"]
    if kind == "fall":  # красные свечи вниз
        x = 860
        y = 200
        for _ in range(13):
            h = rng.randint(40, 130)
            ld.rectangle((x, y, x + 34, y + h), fill=(*glow, 36), outline=(*glow, 90))
            ld.line((x + 17, y - 25, x + 17, y + h + 25), fill=(*glow, 80), width=3)
            x += 52; y += rng.randint(15, 45)
    elif kind == "coins":  # монетки
        for _ in range(16):
            cx, cy, r = rng.randint(820, 1540), rng.randint(110, 820), rng.randint(14, 40)
            ld.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(*accent, 90), width=4)
            ld.ellipse((cx - r // 2, cy - r // 2, cx + r // 2, cy + r // 2), outline=(*accent, 50), width=2)
    elif kind == "chart":  # растущий график
        pts, y = [], 800
        for i, x in enumerate(range(840, 1560, 40)):
            y -= rng.randint(5, 42)
            pts.append((x, max(150, y)))
        ld.line(pts, fill=(*accent, 120), width=7, joint="curve")
        ld.polygon(pts + [(pts[-1][0], 860), (pts[0][0], 860)], fill=(*glow, 28))
    elif kind == "rays":  # золотые лучи
        import math
        cx, cy = 1180, 420
        for i in range(24):
            a0 = math.radians(i * 15)
            a1 = math.radians(i * 15 + 6)
            ld.polygon([(cx, cy), (cx + 1400 * math.cos(a0), cy + 1400 * math.sin(a0)),
                        (cx + 1400 * math.cos(a1), cy + 1400 * math.sin(a1))], fill=(*glow, 26))
    elif kind == "stars":  # звёзды
        for _ in range(70):
            sx, sy, r = rng.randint(80, 1520), rng.randint(80, 820), rng.choice((2, 3, 4, 6))
            ld.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(255, 255, 255, rng.randint(70, 200)))
        for _ in range(4):
            sx, sy = rng.randint(900, 1500), rng.randint(120, 800)
            ld.line((sx - 28, sy, sx + 28, sy), fill=(*accent, 170), width=3)
            ld.line((sx, sy - 28, sx, sy + 28), fill=(*accent, 170), width=3)
    elif kind == "fire":  # языки пламени снизу
        for x in range(60, W - 60, 46):
            h = rng.randint(90, 330)
            ld.polygon([(x, H - 40), (x + 23, H - 40 - h), (x + 46, H - 40)], fill=(*glow, 34))
        for _ in range(26):
            sx, sy = rng.randint(100, 1500), rng.randint(100, 800)
            ld.rectangle((sx, sy, sx + rng.randint(8, 18), sy + rng.randint(5, 10)),
                         fill=rng.choice([(*accent, 170), (255, 220, 90, 170), (120, 230, 255, 170)]))
    elif kind == "nova":  # сверхновая: кольца и лучи
        import math
        cx, cy = 1180, 430
        for r in (160, 300, 450, 620):
            ld.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(*glow, 55), width=3)
        for i in range(36):
            a0 = math.radians(i * 10)
            ld.line((cx, cy, cx + 1400 * math.cos(a0), cy + 1400 * math.sin(a0)), fill=(*accent, 20), width=3)
        for _ in range(90):
            sx, sy, r = rng.randint(80, 1520), rng.randint(80, 820), rng.choice((2, 3, 5))
            ld.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(255, 250, 220, rng.randint(80, 230)))
    return Image.alpha_composite(img, L)


def _pick_art(pct: float, art_path: str | None):
    candidates = []
    if art_path and os.path.isfile(art_path):
        candidates.append(art_path)
    for filename in ART_BY_RESULT[_result_key(pct)]:
        path = os.path.join(ART_DIR, filename)
        if os.path.isfile(path) and path not in candidates:
            candidates.append(path)
    if not candidates:
        return None
    try:
        return Image.open(random.choice(candidates)).convert("RGB")
    except Exception:
        return None


CARDS_DIR = os.path.join(HERE, "pnl_cards")
# Какие карточки к какому уровню: m1_xx / m2_xx — мемы с цитатами (по смыслу цитаты), girl_xx — от +10000%
CARD_FILES = {
    "loss": ["m1_03", "m1_08", "m1_14", "m2_04", "m2_08", "m2_12", "m2_03"],
    "low": ["m1_05", "m1_07", "m1_10", "m1_13", "m2_05", "m2_06"],
    "mid": ["m1_01", "m1_06", "m1_09", "m1_11", "m1_15", "m2_01", "m2_09", "m2_10", "m2_13", "m2_14"],
    "high": ["m1_02", "m1_04", "m1_12", "m1_16", "m2_02", "m2_07", "m2_11", "m2_15", "m2_16"],
    "girl": [f"girl_{i:02d}" for i in range(1, 11)],
}
GIRL_GLOW = {1: (112, 255, 92), 2: (255, 150, 40), 3: (190, 90, 255), 4: (70, 190, 255), 5: (200, 255, 70),
             6: (70, 190, 255), 7: (112, 255, 92), 8: (255, 70, 70), 9: (112, 255, 92), 10: (190, 90, 255)}


def card_tier(pct: float) -> str:
    import quotes
    return quotes.tier(pct)


def _pick_card(tier: str):
    names = [n for n in CARD_FILES[tier] if os.path.isfile(os.path.join(CARDS_DIR, n + ".jpg"))]
    if not names:
        return None, None
    name = random.choice(names)
    return Image.open(os.path.join(CARDS_DIR, name + ".jpg")).convert("RGB"), name


def _glow_text(img, xy, text, font, fill, glow, anchor="ra"):
    d = ImageDraw.Draw(img)
    bbox = d.textbbox(xy, text, font=font, anchor=anchor)
    pad = 100
    mask = Image.new("L", (bbox[2] - bbox[0] + 2 * pad, bbox[3] - bbox[1] + 2 * pad), 0)
    ImageDraw.Draw(mask).text((pad - 0, pad - 0), text, font=font, fill=255, anchor="la")
    blur = mask.filter(ImageFilter.GaussianBlur(24)).point(lambda p: int(p * 0.7))
    layer = Image.new("RGBA", mask.size, (*glow, 0))
    layer.putalpha(blur)
    img.alpha_composite(layer, (int(bbox[0] - pad), int(bbox[1] - pad)))
    ImageDraw.Draw(img).text(xy, text, font=font, fill=fill, anchor=anchor, stroke_width=3, stroke_fill=(0, 0, 0, 230))


# ---------- PNL 2.0: карточки Classic / Premium / Legendary (портрет 900x1260) ----------
WL, HL = 1600, 900  # горизонтальная карточка
STYLE_OF = {  # издание -> (семейство оформления, цвет)
    "Classic": ("classic", (112, 255, 92)), "Red Edition": ("classic", (255, 84, 110)),
    "Premium": ("premium", (176, 92, 255)), "Mythic": ("premium", (70, 220, 255)),
    "Legendary": ("legendary", (255, 195, 55)), "Godlike": ("legendary", (255, 235, 170)),
}
ART_BY_STYLE = {
    "premium": ["shiba_rocket.jpg", "alien_moon.jpg", "crypto_cat.jpg"],
    "legendary": ["chad_trader.jpg", "alien_moon.jpg", "shiba_rocket.jpg"],
}
LOSS_ART = ["wojak_tired.jpg", "degen_crash.jpg"]
GREEN, RED = (88, 255, 120), (255, 84, 110)


def _fmt_pct(pct: float) -> str:
    return f"{pct:+,.1f}%" if abs(pct) < 1000 else f"{pct:+,.0f}%"


def _spark(prices, pct, seed):
    """Точки для мини-графика: фактические цены, если есть, иначе декоративная кривая к итогу."""
    prices = [p for p in (prices or []) if p and p > 0]
    if len(prices) >= 2:
        return prices
    rng = random.Random(seed)
    n, v, out = 28, 1.0, []
    drift = 1.0 if pct >= 0 else -1.0
    for _ in range(n):
        v += rng.uniform(-0.35, 0.6) * drift + 0.12 * drift
        out.append(v)
    return out


def _art_for(style: str, pct: float, art_path):
    if art_path and os.path.isfile(art_path):
        names = [art_path]
    else:
        names = [os.path.join(ART_DIR, n) for n in (LOSS_ART if pct < 0 else ART_BY_STYLE.get(style, []))]
    names = [n for n in names if os.path.isfile(n)]
    if not names:
        return None
    try:
        return Image.open(random.Random(int(abs(pct) * 10)).choice(names)).convert("RGB")
    except Exception:
        return None


def draw_card(symbol: str, pct: float, edition: str = "Classic", *, name: str = "", sol: float | None = None,
              usd: float | None = None, entry: str = "", exit_: str = "", hold: str = "",
              trade_id: str = "", prices=None, token_address: str = "", art_path: str | None = None,
              now_pct: float | None = None, subtitle: str = "", quote: str = "", badge: str = "") -> bytes:
    """Горизонтальная карточка 1600x900: весь текст (тикер, PnL, метрики, цитата) нарисован на самой карточке."""
    style, glow = STYLE_OF.get(edition, STYLE_OF["Classic"])
    good = pct >= 0
    accent = GREEN if good else RED
    if edition == "Classic":
        glow = (112, 255, 92) if good else RED
    top, bot = {"classic": ((7, 20, 14), (2, 6, 6)), "premium": ((28, 8, 54), (6, 3, 16)), "legendary": ((38, 24, 4), (8, 4, 2))}[style]
    img = _vertical_gradient(top, bot).resize((WL, HL)).convert("RGBA")
    d = ImageDraw.Draw(img)
    art = _art_for(style, pct, art_path) if style != "classic" else None
    if art:  # арт справа, затухает влево
        aw = 860
        a = ImageOps.fit(art, (aw, HL), Image.Resampling.LANCZOS).convert("RGBA")
        mask = Image.linear_gradient("L").rotate(90).resize((aw, HL))
        a.putalpha(mask.point(lambda p: int(p * 0.9)))
        img.alpha_composite(a, (WL - aw, 0))
    else:
        for x in range(0, WL, 60):
            d.line((x, 0, x, HL), fill=(*glow, 14), width=1)
        for y in range(0, HL, 60):
            d.line((0, y, WL, y), fill=(*glow, 14), width=1)
        haze = Image.new("RGBA", (WL, HL), (0, 0, 0, 0))
        ImageDraw.Draw(haze).ellipse((900, -250, 1800, 650), fill=(*glow, 60))
        img = Image.alpha_composite(img, haze.filter(ImageFilter.GaussianBlur(100)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, WL - 8, HL - 8), radius=44, outline=(*glow, 255), width=6)
    d.rounded_rectangle((20, 20, WL - 20, HL - 20), radius=36, outline=(*glow, 70), width=2)
    # Лого
    for k, c in enumerate(((20, 241, 149), (90, 140, 240), (153, 69, 255))):
        d.polygon([(70 + 14, 62 + k * 20), (70 + 74, 62 + k * 20), (70 + 60, 78 + k * 20), (70, 78 + k * 20)], fill=c)
    d.text((170, 60), "SOLANA", font=_font(TXT, 24), fill=(240, 240, 250, 255))
    d.text((170, 86), "GEM HUNTER", font=_font(BIG, 32), fill=(255, 255, 255, 255))
    if badge:
        d.rounded_rectangle((WL - 70 - 420, 62, WL - 70, 112), radius=25, fill=(0, 0, 0, 150), outline=(*glow, 220), width=2)
        d.text((WL - 70 - 210, 87), badge, font=_fit(d, badge, TXT, 26, 390, 16), fill=(*glow, 255), anchor="mm")
    # Аватар и тикер
    ticker = "$" + (symbol or "TOKEN").upper().lstrip("$")
    cx, cy, r = 130, 230, 58
    d.ellipse((cx - r - 6, cy - r - 6, cx + r + 6, cy + r + 6), fill=(0, 0, 0, 200), outline=(*glow, 255), width=5)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*glow, 90))
    d.text((cx, cy), ticker[1:2] or "?", font=_font(BIG, 70), fill=(255, 255, 255, 255), anchor="mm")
    d.text((cx + r + 34, cy - (14 if name else 0)), ticker, font=_fit(d, ticker, BIG, 88, 640, 36), fill=(255, 255, 255, 255),
           anchor="lm", stroke_width=3, stroke_fill=(0, 0, 0, 220))
    if name and name.upper() != (symbol or "").upper():
        d.text((cx + r + 36, cy + 44), name[:36], font=_font(TXT, 26), fill=(190, 200, 215, 255), anchor="lm")
    # Главная цифра + стрелка
    value = _fmt_pct(pct)
    vf = _fit(d, value, BIG, 190, 690, 70)
    _glow_text(img, (64, 320), value, vf, (*accent, 255), accent, anchor="la")
    d = ImageDraw.Draw(img)
    w = d.textlength(value, font=vf)
    ax, ay = 64 + w + 44, 320 + vf.size * 0.62
    tri = [(ax, ay - 36), (ax + 42, ay + 22), (ax - 42, ay + 22)] if good else [(ax, ay + 22), (ax + 42, ay - 36), (ax - 42, ay - 36)]
    d.polygon(tri, fill=(*accent, 255))
    sub = []
    if sol is not None:
        sub.append(f"{sol:+,.2f} SOL")
    if usd is not None:
        sub.append(f"({'+' if usd >= 0 else '-'}${abs(usd):,.0f})")
    sub_txt = " ".join(sub) or subtitle
    y = 320 + vf.size + 18
    if sub_txt:
        d.text((68, y), sub_txt, font=_font(TXT, 40), fill=(235, 240, 250, 255))
    if now_pct is not None:
        nt = f"NOW {_fmt_pct(now_pct)}"
        nx = 68 + (d.textlength(sub_txt, font=_font(TXT, 40)) + 40 if sub_txt else 0)
        d.text((nx, y + 4), nt, font=_font(TXT, 34), fill=(*(GREEN if now_pct >= 0 else RED), 255),
               stroke_width=2, stroke_fill=(0, 0, 0, 220))
    # График
    pts = _spark(prices, pct, int(abs(pct) * 100) + len(symbol or ""))
    gx0, gx1, gy0, gy1 = 66, 800, 575, 690
    lo, hi = min(pts), max(pts)
    span = (hi - lo) or 1.0
    xy = [(gx0 + k * (gx1 - gx0) / (len(pts) - 1), gy1 - (v - lo) / span * (gy1 - gy0)) for k, v in enumerate(pts)]
    lay = Image.new("RGBA", (WL, HL), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    ld.polygon(xy + [(gx1, gy1 + 14), (gx0, gy1 + 14)], fill=(*accent, 38))
    ld.line(xy, fill=(*accent, 255), width=6, joint="curve")
    img.alpha_composite(lay)
    d = ImageDraw.Draw(img)
    # Entry / Exit / Hold
    d.line((64, 725, 800, 725), fill=(255, 255, 255, 40), width=2)
    cols = [("Entry", entry or "—"), ("Exit", exit_ or "—"), ("Hold", hold or "—")]
    for k, (lab, val) in enumerate(cols):
        x = 68 + k * 250
        d.text((x, 742), lab, font=_font(TXT, 26), fill=(170, 180, 195, 255))
        d.text((x, 778), val, font=_fit(d, val, TXT, 36, 235, 20), fill=(255, 255, 255, 255))
    # Цитата на карточке
    if quote:
        qf = _fit(d, quote, TXT, 34, 640, 20)
        d.rounded_rectangle((WL - 70 - 700, 640, WL - 70, 720), radius=24, fill=(0, 0, 0, 165), outline=(*glow, 190), width=2)
        d.text((WL - 70 - 350, 680), quote, font=qf, fill=(250, 245, 255, 255), anchor="mm")
    # Низ: номер, QR, бейдж стиля
    tid = f"#{trade_id}" if trade_id else f"#{int(abs(pct) * 7) % 10000:04d}"
    label = {"classic": "Powered by Solana Gem Hunter", "premium": "Solana Gem Hunter", "legendary": "LEGENDARY"}[style]
    if style == "classic":
        d.text((WL - 70, 800), label, font=_font(TXT, 28), fill=(235, 240, 245, 255), anchor="rm")
        d.text((WL - 70 - 6, 760), tid, font=_font(TXT, 30), fill=(*glow, 255), anchor="rm")
    else:
        qr_ok = False
        if token_address:
            try:
                import qrcode
                qr = qrcode.make(f"https://solscan.io/token/{token_address}").convert("RGBA")
                qr.thumbnail((110, 110))
                img.alpha_composite(qr, (WL - 70 - 110, 740))
                qr_ok = True
            except Exception:
                pass
        if not qr_ok:
            qx, qy = WL - 70 - 110, 740
            d.rounded_rectangle((qx, qy, qx + 110, qy + 110), radius=12, outline=(*glow, 200), width=3)
            for gx in range(3):
                for gy in range(3):
                    if (gx + gy) % 2 == 0:
                        d.rectangle((qx + 20 + gx * 26, qy + 20 + gy * 26, qx + 38 + gx * 26, qy + 38 + gy * 26), fill=(255, 255, 255, 230))
        d.text((WL - 70 - 140, 770), tid, font=_font(TXT, 32), fill=(*glow, 255), anchor="rm")
        d.text((WL - 70 - 140, 810), label, font=_font(TXT, 28), fill=(*glow, 255) if style == "legendary" else (235, 240, 245, 255), anchor="rm")
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=92, optimize=True)
    return out.getvalue()


def render(name: str, symbol: str, pct: float, category: str, called: str, age: str,
           art_path: str | None = None, now_pct: float | None = None, edition: str = "Classic") -> bytes:
    """Карточка результата (пик PnL, %). Цифры фактические; вся подпись (название, звонок, возраст, цитата) — на самой карточке."""
    import quotes
    mult = f"x{max(1 + pct / 100, 0):,.1f}"
    return draw_card(symbol or name, pct, edition, name=name, hold=age or "", entry=called.replace("Called at ", "") if called else "",
                     art_path=art_path, now_pct=now_pct, subtitle=f"PEAK {mult}", quote=quotes.quote(pct),
                     badge=f"{_badge(_result_key(pct))} · {mult}")


def render_trade_card(name: str, symbol: str, pnl_pct: float, pnl_usd: float,
                      investment_usd: float, entry_price: float, exit_price: float,
                      holding: str, trade_id: str, edition: str = "Classic",
                      token_address: str = "", fills: list[dict] | None = None) -> bytes:
    """Карточка закрытой Paper-сделки: все метрики берутся из сохранённой позиции."""
    import quotes
    prices = [float(f.get("eff") or f.get("price") or 0) for f in (fills or [])]
    return draw_card(symbol or name, pnl_pct, edition, name=name, usd=pnl_usd,
                     entry=f"${entry_price:.6g}", exit_=f"${exit_price:.6g}", hold=holding or "N/A",
                     trade_id=trade_id or "", prices=prices, token_address=token_address,
                     quote=quotes.quote(pnl_pct), badge=f"PAPER · INVESTED ${investment_usd:,.0f}")
