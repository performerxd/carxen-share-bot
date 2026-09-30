"""Simple per-user rate limiting for messages and callbacks."""
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

MIN_INTERVAL_SECONDS = 0.5
_user_last: dict[int, float] = {}


class ThrottlingMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        if tg_user is None or tg_user.is_bot:
            return await handler(event, data)
        now = time.monotonic()
        last = _user_last.get(tg_user.id, 0.0)
        if now - last < MIN_INTERVAL_SECONDS:
            if isinstance(event, CallbackQuery):
                try:
                    await event.answer("⏳ Too fast, please slow down.", show_alert=False)
                except Exception:
                    pass
            return None
        _user_last[tg_user.id] = now
        if len(_user_last) > 10000:
            cutoff = now - 60
            for uid in [uid for uid, ts in _user_last.items() if ts < cutoff]:
                _user_last.pop(uid, None)
        return await handler(event, data)
