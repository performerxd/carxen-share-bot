"""Telegram alerts for admin panel security events (login, lockout)."""
import asyncio
import html
from datetime import datetime, timezone

import httpx

from app.core.config import settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)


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


def notify_admins(text: str) -> None:
    """Fire-and-forget alert; never blocks or fails the HTTP request."""
    if not bool(settings.login_alerts_enabled):
        return
    if not (settings.bot_token or "").strip():
        return
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(send_admin_alert(text))
    except RuntimeError:
        logger.warning("security_alert_no_event_loop")


def _e(value: object) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def login_success_alert(username: str, meta: dict) -> str:
    lines = [
        "🔐 <b>Admin panel login</b>",
        "Status: ✅ Success",
        f"User: <code>{_e(username)}</code>",
        f"IP: <code>{_e(meta.get('ip'))}</code>",
        f"Device: {_e(meta.get('device'))}",
        f"User-Agent: <code>{_e(meta.get('user_agent') or '-')}</code>",
        f"Time: {_now()}",
    ]
    if meta.get("forwarded_for"):
        lines.append(f"X-Forwarded-For: <code>{_e(meta['forwarded_for'])}</code>")
    return "\n".join(lines)


def login_failed_alert(username: str, meta: dict, attempts: int) -> str:
    return "\n".join(
        [
            "🚨 <b>Admin panel — failed login attempts</b>",
            f"Username tried: <code>{_e(username)}</code>",
            f"IP: <code>{_e(meta.get('ip'))}</code>",
            f"Device: {_e(meta.get('device'))}",
            f"User-Agent: <code>{_e(meta.get('user_agent') or '-')}</code>",
            f"Failures in window: <b>{attempts}</b>",
            f"Time: {_now()}",
        ]
    )


def login_locked_alert(username: str, meta: dict, minutes: int) -> str:
    return "\n".join(
        [
            "🛑 <b>Admin panel locked (brute-force protection)</b>",
            f"Too many failed logins. Locked for {minutes} min.",
            f"Username tried: <code>{_e(username)}</code>",
            f"IP: <code>{_e(meta.get('ip'))}</code>",
            f"Device: {_e(meta.get('device'))}",
            f"User-Agent: <code>{_e(meta.get('user_agent') or '-')}</code>",
            f"Time: {_now()}",
        ]
    )
