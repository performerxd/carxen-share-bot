"""Direct Telegram HTTP gateway for the web/admin process (no aiogram dependency).

Used by the admin panel for support replies and broadcasts, so the web process
never depends on the bot process being alive.
"""
import asyncio
from typing import Any

import httpx

from app.core.config import settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)

API_BASE = "https://api.telegram.org"
RATE_PER_SECOND = 20  # safe broadcast rate, below Telegram's ~30 msg/s
SEND_TIMEOUT = 30.0


class TelegramGateway:
    def __init__(self, bot_token: str | None = None) -> None:
        self._token = bot_token or settings.bot_token

    async def _call(self, method: str, payload: dict[str, Any]) -> tuple[bool, int | None]:
        """Returns (ok, http_or_api_status). 403 means the recipient blocked the bot."""
        url = f"{API_BASE}/bot{self._token}/{method}"
        try:
            async with httpx.AsyncClient(timeout=SEND_TIMEOUT) as client:
                response = await client.post(url, json=payload)
        except httpx.HTTPError as exc:
            logger.error("telegram_request_failed method=%s error=%s", method, type(exc).__name__)
            return False, None
        if response.status_code == 200:
            data = response.json()
            return bool(data.get("ok")), None
        if response.status_code == 403:
            return False, 403
        logger.warning(
            "telegram_api_error method=%s status=%s body=%s",
            method,
            response.status_code,
            response.text[:200],
        )
        return False, response.status_code

    async def send_message(self, chat_id: int, text: str) -> tuple[bool, int | None]:
        return await self._call(
            "sendMessage",
            {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
             "disable_web_page_preview": True},
        )

    async def send_content(
        self,
        chat_id: int,
        content_type: str,
        text: str | None,
        file_id: str | None,
    ) -> tuple[bool, int | None]:
        """Send broadcast content by type with plain text (HTML) formatting."""
        if content_type == "text" or not file_id:
            return await self.send_message(chat_id, text or "")
        method_map = {
            "photo": "sendPhoto",
            "video": "sendVideo",
            "animation": "sendAnimation",
            "document": "sendDocument",
            "audio": "sendAudio",
        }
        method = method_map.get(content_type)
        if method is None:
            return await self.send_message(chat_id, text or "")
        payload: dict[str, Any] = {"chat_id": chat_id, method.split("send")[1].lower(): file_id}
        if method == "sendAnimation":
            payload["animation"] = file_id
        if text:
            payload["caption"] = text
        return await self._call(method, payload)


async def run_broadcast(
    broadcast_id: int,
    session_factory,
    audience_ids: list[int],
    content_type: str,
    text: str | None,
    file_id: str | None,
) -> None:
    """Deliver a broadcast with safe rate limiting and per-user error handling."""
    from app.database.models import BroadcastStatus
    from app.database.repositories.broadcasts import BroadcastRepository

    gateway = TelegramGateway()
    interval = 1.0 / RATE_PER_SECOND
    delivered = failed = blocked = 0

    async with session_factory() as session:
        repo = BroadcastRepository(session)
        broadcast = await repo.get_by_id(broadcast_id)
        if broadcast is None:
            return
        broadcast.status = BroadcastStatus.RUNNING
        await session.commit()

    for chat_id in audience_ids:
        ok, status = await gateway.send_content(chat_id, content_type, text, file_id)
        if ok:
            delivered += 1
        elif status == 403:
            blocked += 1
        else:
            failed += 1
        await asyncio.sleep(interval)

        if (delivered + failed + blocked) % 50 == 0:
            async with session_factory() as session:
                repo = BroadcastRepository(session)
                broadcast = await repo.get_by_id(broadcast_id)
                if broadcast:
                    broadcast.delivered = delivered
                    broadcast.failed = failed
                    broadcast.blocked = blocked
                    broadcast.sent = delivered + failed + blocked
                await session.commit()

    from app.database.base import utcnow

    async with session_factory() as session:
        repo = BroadcastRepository(session)
        broadcast = await repo.get_by_id(broadcast_id)
        if broadcast:
            broadcast.delivered = delivered
            broadcast.failed = failed
            broadcast.blocked = blocked
            broadcast.sent = delivered + failed + blocked
            broadcast.status = BroadcastStatus.DONE
            broadcast.finished_at = utcnow()
        await session.commit()

    logger.info(
        "broadcast_finished id=%s delivered=%d failed=%d blocked=%d",
        broadcast_id,
        delivered,
        failed,
        blocked,
    )
