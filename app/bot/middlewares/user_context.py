"""Registers/updates the user, enforces block list and maintenance mode."""
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.core.config import settings
from app.core.logging_config import get_logger
from app.bot import texts
from app.services.settings_service import KEY_MAINTENANCE, get_setting
from app.services.user_service import register_or_update

logger = get_logger(__name__)


class UserContextMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        session = data.get("session")
        tg_user = data.get("event_from_user")
        if session is None or tg_user is None or tg_user.is_bot:
            return await handler(event, data)

        user = await register_or_update(session, tg_user)
        if user.is_blocked:
            logger.info("blocked_user_attempt telegram_id=%s", tg_user.id)
            return None

        maintenance = (await get_setting(session, KEY_MAINTENANCE, "false")).strip().lower() == "true"
        if maintenance and tg_user.id not in settings.admin_id_list:
            from aiogram.types import CallbackQuery, Message

            if isinstance(event, Message):
                await event.answer(texts.MAINTENANCE)
            elif isinstance(event, CallbackQuery):
                await event.answer("🛠 Maintenance in progress. Please try again later.", show_alert=True)
            return None

        data["db_user"] = user
        return await handler(event, data)
