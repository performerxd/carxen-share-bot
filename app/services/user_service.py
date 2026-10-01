"""User registration/update logic driven by Telegram updates."""
from aiogram.types import User as TgUser
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging_config import get_logger
from app.database.models import User
from app.database.repositories.users import UserRepository

logger = get_logger(__name__)


async def register_or_update(session: AsyncSession, tg_user: TgUser) -> User:
    """Create the user if missing, otherwise refresh their Telegram profile data."""
    users = UserRepository(session)
    user = await users.get_by_telegram_id(tg_user.id)
    username = tg_user.username
    first_name = (tg_user.first_name or "")[:128] or None
    last_name = (tg_user.last_name or "")[:128] or None
    language = (tg_user.language_code or "")[:16] or None
    if user is None:
        user = await users.create(
            telegram_id=tg_user.id,
            username=username,
            first_name=first_name,
            last_name=last_name,
            language_code=language,
        )
        logger.info("user_registered telegram_id=%s username=%s", tg_user.id, username)
    else:
        user = await users.update_from_telegram(
            user,
            username=username,
            first_name=first_name,
            last_name=last_name,
            language_code=language,
        )
    return user


def build_referral_link(user: User, bot_username: str) -> str:
    return f"https://t.me/{bot_username.lstrip('@')}?start=ref_{user.telegram_id}"
