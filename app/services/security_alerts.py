"""Telegram alerts for admin panel security events (login, lockout)."""
import asyncio
import html
import ipaddress
import threading
import time
from datetime import datetime, timezone

import httpx

from app.core.config import settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)

# Strong references to in-flight alert tasks so they are never garbage-collected
# before the HTTP request to Telegram completes.
_background_tasks: set[asyncio.Task] = set()

# Global alert throttles: failed/lock alerts are capped so an attacker cannot
# flood the admin Telegram chats with notifications.
_alert_throttle_lock = threading.Lock()
_last_failed_alert = 0.0
_last_locked_alert = 0.0
FAILED_ALERT_INTERVAL = 300.0   # one failed-login alert per 5 minutes
LOCKED_ALERT_INTERVAL = 60.0    # one lockout alert per minute


def _throttled(kind: str) -> bool:
    global _last_failed_alert, _last_locked_alert
    now = time.time()
    with _alert_throttle_lock:
        if kind == "failed":
            if now - _last_failed_alert < FAILED_ALERT_INTERVAL:
                return True
            _last_failed_alert = now
        else:
            if now - _last_locked_alert < LOCKED_ALERT_INTERVAL:
                return True
            _last_locked_alert = now
    return False


def _spawn(coro) -> None:
    task = asyncio.get_running_loop().create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


def _targets() -> list[int]:
    return list(settings.admin_id_list)


async def send_admin_alert(text: str) -> None:
    """Send an HTML message to every configured admin via the Telegram Bot API."""
    token = (settings.bot_token or "").strip()
    if not token:
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    async with httpx.AsyncClient(timeout=10.0) as client:
        for chat_id in _targets():
            try:
                await client.post(
                    url,
                    json={
                        "chat_id": chat_id,
                        "text": text[:3900],
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                    },
                )
            except Exception as exc:
                logger.warning("security_alert_failed chat_id=%s error=%s", chat_id, type(exc).__name__)


async def lookup_geo(ip: str) -> dict | None:
    """Best-effort IP geolocation (country/city/ISP/ASN) for alert enrichment."""
    try:
        addr = ipaddress.ip_address(ip)
        if addr.is_private or addr.is_loopback or addr.is_reserved:
            return None
    except ValueError:
        return None
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(
                f"https://ipwho.is/{ip}",
                params={"fields": "success,country,region,city,connection,timezone"},
            )
            data = resp.json()
        if not isinstance(data, dict) or not data.get("success"):
            return None
        conn = data.get("connection") or {}
        return {
            "country": data.get("country") or "",
            "region": data.get("region") or "",
            "city": data.get("city") or "",
            "isp": conn.get("isp") or conn.get("org") or "",
            "asn": conn.get("asn") or "",
            "timezone": (data.get("timezone") or {}).get("id") or "",
        }
    except Exception as exc:
        logger.debug("geo_lookup_failed ip=%s error=%s", ip, type(exc).__name__)
        return None


def _schedule(coro) -> None:
    if not bool(settings.login_alerts_enabled):
        coro.close()
        return
    if not (settings.bot_token or "").strip():
        coro.close()
        return
    try:
        _spawn(coro)
    except RuntimeError:
        coro.close()
        logger.warning("security_alert_no_event_loop")


def notify_admins(text: str) -> None:
    """Fire-and-forget alert; never blocks or fails the HTTP request."""
    if not bool(settings.login_alerts_enabled):
        return
    if not (settings.bot_token or "").strip():
        return
    try:
        _spawn(send_admin_alert(text))
    except RuntimeError:
        logger.warning("security_alert_no_event_loop")


def _e(value: object) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _geo_lines(geo: dict | None) -> list[str]:
    if not geo:
        return []
    place = ", ".join(p for p in (geo.get("city"), geo.get("region"), geo.get("country")) if p)
    lines: list[str] = []
    if place:
        lines.append(f"Location: {_e(place)}")
    network_parts = [p for p in (geo.get("isp"), f"AS{geo['asn']}" if geo.get("asn") else "") if p]
    if network_parts:
        lines.append(f"Network: {_e(' · '.join(network_parts))}")
    if geo.get("timezone"):
        lines.append(f"IP timezone: {_e(geo['timezone'])}")
    return lines


def _request_lines(meta: dict) -> list[str]:
    lines = [
        f"IP: <code>{_e(meta.get('ip'))}</code>",
        f"Device: {_e(meta.get('device'))}",
        f"User-Agent: <code>{_e(meta.get('user_agent') or '-')}</code>",
    ]
    if meta.get("forwarded_for"):
        lines.append(f"X-Forwarded-For: <code>{_e(meta['forwarded_for'])}</code>")
    return lines


def login_success_alert(username: str, meta: dict, geo: dict | None = None) -> str:
    lines = [
        "🔐 <b>Admin panel login</b>",
        "Status: ✅ Success",
        f"User: <code>{_e(username)}</code>",
        *_request_lines(meta),
        *_geo_lines(geo),
        f"Time: {_now()}",
    ]
    return "\n".join(lines)


def login_failed_alert(username: str, meta: dict, attempts: int, geo: dict | None = None) -> str:
    return "\n".join(
        [
            "🚨 <b>Admin panel — failed login attempts</b>",
            f"Username tried: <code>{_e(username)}</code>",
            *_request_lines(meta),
            *_geo_lines(geo),
            f"Failures in window: <b>{attempts}</b>",
            f"Time: {_now()}",
        ]
    )


def login_locked_alert(username: str, meta: dict, minutes: int, geo: dict | None = None) -> str:
    return "\n".join(
        [
            "🛑 <b>Admin panel locked (brute-force protection)</b>",
            f"Too many failed logins. Locked for {minutes} min.",
            f"Username tried: <code>{_e(username)}</code>",
            *_request_lines(meta),
            *_geo_lines(geo),
            f"Time: {_now()}",
        ]
    )


async def _emit(kind: str, username: str, meta: dict, **extra) -> None:
    geo = await lookup_geo(str(meta.get("ip") or ""))
    if kind == "success":
        text = login_success_alert(username, meta, geo)
    elif kind == "failed":
        text = login_failed_alert(username, meta, int(extra.get("attempts") or 0), geo)
    else:
        text = login_locked_alert(username, meta, int(extra.get("minutes") or 0), geo)
    await send_admin_alert(text)


def notify_login_success(username: str, meta: dict) -> None:
    _schedule(_emit("success", username, meta))


def notify_login_failed(username: str, meta: dict, attempts: int) -> None:
    if _throttled("failed"):
        return
    _schedule(_emit("failed", username, meta, attempts=attempts))


def notify_login_locked(username: str, meta: dict, minutes: int) -> None:
    if _throttled("locked"):
        return
    _schedule(_emit("locked", username, meta, minutes=minutes))
