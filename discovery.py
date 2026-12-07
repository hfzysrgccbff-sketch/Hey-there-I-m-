"""Opt-in discovery alerts and shareable Telegram cards."""
from __future__ import annotations
import io
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ART_DIR = os.path.join(HERE, "pnl_meme_art")
FONT_BOLD = os.path.join(HERE, "assets", "OpenSans-Bold.ttf")
FONT_DISPLAY = os.path.join(HERE, "assets", "LilitaOne-Regular.ttf")
W, H = 1280, 720


def subscribers(db_module) -> set[str]:
    raw = db_module.kv_get("discovery_subscribers", [])
    return {str(x) for x in raw if str(x).lstrip("-").isdigit()} if isinstance(raw, list) else set()


def set_subscriber(db_module, chat_id, enabled: bool) -> bool:
    ids = subscribers(db_module)
    key = str(chat_id)
    before = key in ids
    if enabled:
        ids.add(key)
    else:
        ids.discard(key)
    db_module.kv_set("discovery_subscribers", sorted(ids))
    return before != enabled


def _font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def _fmt_price(v: float) -> str:
    import math
    a = abs(v)
    if a >= 1:
        return "$" + f"{v:,.4f}".rstrip("0").rstrip(".")
    dgt = min(20, max(2, -math.floor(math.log10(a)) + 3))
    return "$" + f"{v:.{dgt}f}".rstrip("0").rstrip(".")


def render_card(signal: dict) -> bytes:
    """Create a compact discovery card using observed signal metrics only."""
    name = str(signal.get("name") or "Unknown token")[:36]
    symbol = str(signal.get("symbol") or "TOKEN")[:14].upper()
    mint = str(signal.get("mint") or "")
    price = signal.get("price")
    liq = signal.get("liquidity")
    early = signal.get("early")
    metrics = signal.get("metrics") or {}
    score = metrics.get("gem_score", metrics.get("score"))
    risk = metrics.get("risk")

    img = Image.new("RGB", (W, H), (7, 8, 18))
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-180, -150, 680, 690), fill=(130, 60, 255, 70))
    gd.ellipse((760, -200, 1450, 540), fill=(0, 235, 190, 45))
    glow = glow.filter(ImageFilter.GaussianBlur(95))
    img = Image.alpha_composite(img.convert("RGBA"), glow)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((28, 28, W-28, H-28), radius=34, outline=(148, 95, 255, 220), width=3)
    d.rounded_rectangle((54, 48, 340, 105), radius=20, fill=(25, 15, 48, 235), outline=(174, 115, 255, 180), width=2)
    d.text((78, 62), "◆ GEM HUNTER", font=_font(FONT_BOLD, 27), fill=(245, 239, 255))
    d.text((W-65, 66), "SOLANA DISCOVERY", font=_font(FONT_BOLD, 22), fill=(177, 168, 205), anchor="ra")

    # Pick an original project meme illustration; no external image dependency.
    candidates = []
    try:
        candidates = [ART_DIR + "/" + f for f in os.listdir(ART_DIR)
                      if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))]
    except OSError:
        pass
    if candidates:
        import random
        try:
            art = Image.open(random.choice(candidates)).convert("RGBA")
            art.thumbnail((490, 490), Image.Resampling.LANCZOS)
            img.alpha_composite(art, (52, 160))
        except Exception:
            pass

    d = ImageDraw.Draw(img)
    d.text((590, 165), symbol, font=_font(FONT_DISPLAY, 96), fill=(255, 255, 255))
    d.text((595, 270), name, font=_font(FONT_BOLD, 34), fill=(201, 192, 220))
    d.text((590, 360), "NEW GEM FOUND", font=_font(FONT_BOLD, 29), fill=(122, 255, 178))
    cards = [
        ("PRICE", _fmt_price(float(price)) if isinstance(price, (int, float)) and price > 0 else "UNKNOWN"),
        ("LIQUIDITY", f"${float(liq):,.0f}" if isinstance(liq, (int, float)) and liq >= 0 else "UNKNOWN"),
        ("EARLY SCORE", str(early) if early is not None else "UNKNOWN"),
        ("GEM SCORE", str(score) if score is not None else "UNKNOWN"),
        ("RISK", str(risk) if risk is not None else "UNKNOWN"),
    ]
    x, y = 590, 430
    for i, (label, value) in enumerate(cards):
        col = i % 3
        row = i // 3
        bx = x + col * 205
        by = y + row * 100
        d.rounded_rectangle((bx, by, bx+188, by+76), radius=15, fill=(19, 19, 36, 235), outline=(85, 72, 122, 190), width=2)
        d.text((bx+14, by+10), label, font=_font(FONT_BOLD, 15), fill=(157, 148, 181))
        d.text((bx+14, by+34), value[:18], font=_font(FONT_BOLD, 23), fill=(240, 255, 245))
    d.text((60, H-66), mint[:8] + "…" + mint[-6:] if mint else "MINT UNKNOWN",
           font=_font(FONT_BOLD, 18), fill=(145, 139, 165))
    d.text((W-60, H-66), "DYOR · NOT FINANCIAL ADVICE", font=_font(FONT_BOLD, 17),
           fill=(145, 139, 165), anchor="ra")
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=91, optimize=True)
    return out.getvalue()
