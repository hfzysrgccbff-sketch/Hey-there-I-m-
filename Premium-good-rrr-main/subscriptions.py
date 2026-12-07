"""Server-side subscription plans and entitlements. No payment provider is assumed."""
from datetime import datetime, timedelta, timezone

PLANS = {
    "free":  {"label": "Free",  "watch_limit": 10,  "wallet_limit": 3,  "smart_money": False, "advanced_alerts": False},
    "pro":   {"label": "Pro",   "watch_limit": 100, "wallet_limit": 25, "smart_money": True,  "advanced_alerts": True},
    "elite": {"label": "Elite", "watch_limit": 500, "wallet_limit": 100,"smart_money": True,  "advanced_alerts": True},
}


def _parse_expiry(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def effective_plan(row, now=None):
    now = now or datetime.now(timezone.utc)
    if not row:
        return "free"
    plan = str(row["plan"] or "free").lower()
    if plan not in PLANS:
        plan = "free"
    expiry = _parse_expiry(row["expires_at"])
    if expiry and expiry <= now:
        return "free"
    return plan


def entitlements(plan):
    return dict(PLANS.get(plan, PLANS["free"]))


def subscription_payload(conn, uid, owner=False):
    if owner:
        return {"plan": "elite", "label": "Owner", "expires_at": None,
                "watch_limit": 10**9, "wallet_limit": 10**9,
                "smart_money": True, "advanced_alerts": True, "owner": True}
    row = conn.execute("SELECT plan, expires_at FROM subscriptions WHERE user_id=?", (str(uid),)).fetchone()
    plan = effective_plan(row)
    out = entitlements(plan)
    out.update({"plan": plan, "expires_at": row["expires_at"] if row else None, "owner": False})
    return out


def set_subscription(conn, uid, plan, days=None, expires_at=None):
    plan = str(plan or "").lower()
    if plan not in PLANS:
        raise ValueError("Тариф должен быть free, pro или elite")
    if days is not None:
        if isinstance(days, bool) or int(days) < 1 or int(days) > 3650:
            raise ValueError("Срок должен быть от 1 до 3650 дней")
        expires_at = (datetime.now(timezone.utc) + timedelta(days=int(days))).isoformat() if plan != "free" else None
    elif expires_at:
        parsed = _parse_expiry(expires_at)
        if not parsed or parsed <= datetime.now(timezone.utc):
            raise ValueError("Дата окончания должна быть будущей датой ISO-8601")
        expires_at = parsed.isoformat()
    else:
        expires_at = None
    conn.execute("""INSERT INTO subscriptions(user_id, plan, expires_at, updated_at)
                    VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                    plan=excluded.plan, expires_at=excluded.expires_at, updated_at=excluded.updated_at""",
                 (str(uid), plan, expires_at, datetime.now(timezone.utc).isoformat()))
    return {"plan": plan, "expires_at": expires_at, **entitlements(plan)}


def admin_list(conn, users):
    rows = {str(r["user_id"]): r for r in conn.execute("SELECT user_id, plan, expires_at FROM subscriptions")}
    out = []
    for uid, label in users.items():
        row = rows.get(str(uid))
        plan = effective_plan(row) if row else "free"
        out.append({"user_id": str(uid), "label": label, "plan": plan, "expires_at": row["expires_at"] if row else None})
    return out
