"""Custom filters."""
from aiogram.filters import BaseFilter
from aiogram.types import Message, CallbackQuery, TelegramObject

from app.core.config import settings


class IsAdmin(BaseFilter):
    """Allows only Telegram IDs configured as admins (ADMIN_ID / ADMIN_IDS)."""

    async def __call__(self, event: TelegramObject) -> bool:
        user = getattr(event, "from_user", None)
        if user is None:
            return False
        return user.id in settings.admin_id_list


class IsVerifiedUser(BaseFilter):
    """Allows only users marked verified in the database (requires db_user in data)."""

    async def __call__(self, event: TelegramObject, db_user=None) -> bool:
        return bool(db_user is not None and db_user.is_verified)
