import asyncio, os, tempfile
os.environ.update(BOT_TOKEN="1:AAFakeFakeFakeFakeFakeFakeFakeFakeFake", OWNER_CHAT_ID="42")
import db, main

def setup_module(_):
    db.init(tempfile.mkdtemp())
    main.PROFILES.clear(); main.USERS.clear(); main.USER_SETTINGS.clear()

def test_create_independent_modes_and_delete():
    a = main.profile_create("Runner", "degen")
    b = main.profile_create("Gems", "classic")
    assert a != b and int(a) >= main.PROFILE_BASE
    assert main.is_allowed(a) and int(a) in main.recipients()
    fa, fb = main.snapshot_filters(a), main.snapshot_filters(b)
    assert fa != fb  # режимы дают разные фильтры
    main.USER_SETTINGS[a]["SL_PCT"] = 11.0
    assert main.uset(b, "SL_PCT") != 11.0  # настройки не смешиваются
    assert main.subscriptions.subscription_payload(db.db(), a, False)["smart_money"]
    assert [p["label"] for p in main.profiles_payload()] == ["Runner", "Gems"]
    for bad in (("", "degen"), ("X", "nope"), ("Runner", "degen")):
        try:
            main.profile_create(*bad); assert False
        except ValueError:
            pass
    main.profile_delete(a)
    assert a not in main.PROFILES and a not in main.USERS and a not in main.USER_SETTINGS

def test_broadcast_routes_profile_to_owner():
    pid = main.profile_create("Routed", "degen")
    sent = []
    class B:
        async def send_message(self, chat, text, **kw): sent.append((chat, text))
    main.bot = B()
    asyncio.run(main.broadcast("hello", to=[pid]))
    assert sent == [(int(main.OWNER_CHAT_ID), "<b>[Routed]</b>\nhello")]
