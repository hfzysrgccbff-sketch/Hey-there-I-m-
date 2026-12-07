"""Локальный стенд для проверки Mini App вне Telegram (НЕ для продакшена).
Подписывает initData токеном бота из .env и проксирует страницу с :8080 на :8081.
Запуск: python tools/preview_harness.py
"""
import hashlib, hmac, json, os, time
from urllib.parse import urlencode
import aiohttp
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "")
UID = os.getenv("OWNER_CHAT_ID", "")
UPSTREAM = "http://127.0.0.1:8080"

def init_data() -> str:
    pairs = {"auth_date": str(int(time.time())), "query_id": "AAharness",
             "user": json.dumps({"id": int(UID), "first_name": "Owner"}, separators=(",", ":"))}
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)

async def index(request):
    async with aiohttp.ClientSession() as s, s.get(UPSTREAM + "/") as r:
        html = await r.text()
    mock = ("<script>window.Telegram={WebApp:{initData:%s,ready(){},expand(){},setHeaderColor(){},setBackgroundColor(){},"
            "disableVerticalSwipes(){},HapticFeedback:{impactOccurred(){},notificationOccurred(){}},themeParams:{},colorScheme:'dark'}}</script>") % json.dumps(init_data())
    html = html.replace('<script src="https://telegram.org/js/telegram-web-app.js"></script>', mock)
    return web.Response(text=html, content_type="text/html")

async def proxy(request):
    async with aiohttp.ClientSession() as s, s.request(request.method, UPSTREAM + request.path_qs,
            headers={"X-Init-Data": init_data(), "Content-Type": "application/json"}, data=await request.read()) as r:
        return web.Response(body=await r.read(), status=r.status, content_type="application/json")

app = web.Application()
app.add_routes([web.get("/", index), web.route("*", "/api/{tail:.*}", proxy)])
if __name__ == "__main__":
    web.run_app(app, host="127.0.0.1", port=8081)
