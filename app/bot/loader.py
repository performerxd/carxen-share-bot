"""Bot & dispatcher factory. Shared by polling mode and webhook mode."""
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.base import BaseStorage
from aiogram.fsm.storage.memory import MemoryStorage

from app.bot.handlers import admin, fallback, navigation, start, support, verification
from app.bot.middlewares.db import DbSessionMiddleware
from app.bot.middlewares.throttle import ThrottlingMiddleware
from app.bot.middlewares.user_context import UserContextMiddleware
from app.core.config import settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)


def create_bot() -> Bot:
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    # Premium-emoji rejections must never silently kill a message.
    from app.bot.emoji_fallback import PremiumEmojiFallbackMiddleware

    bot.session.middleware(PremiumEmojiFallbackMiddleware())
    return bot


def create_storage() -> BaseStorage:
    if not settings.redis_url:
        return MemoryStorage()
    try:
        from aiogram.fsm.storage.redis import RedisStorage

        storage = RedisStorage.from_url(settings.redis_url)
        logger.info("FSM storage: redis")
        return storage
    except Exception as exc:
        logger.warning("Redis unavailable (%s), falling back to memory storage", type(exc).__name__)
        return MemoryStorage()


def create_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=create_storage())

    # Order matters: throttle -> db session -> user context
    dp.update.outer_middleware(ThrottlingMiddleware())
    dp.update.outer_middleware(DbSessionMiddleware())
    dp.update.outer_middleware(UserContextMiddleware())

    dp.include_router(admin.router)        # admin commands first (admins bypass user flows)
    dp.include_router(start.router)        # /start
    dp.include_router(verification.router)  # verify callback
    dp.include_router(support.router)      # support FSM (state-scoped)
    dp.include_router(navigation.router)   # verified navigation & content
    dp.include_router(fallback.router)     # catch-all
    return dp


async def set_bot_commands(bot: Bot) -> None:
    from aiogram.types import BotCommand, BotCommandScopeChat, BotCommandScopeDefault

    default_commands = [
        BotCommand(command="start", description="Start the bot / main menu"),
        BotCommand(command="support", description="Contact support"),
    ]
    admin_commands = default_commands + [
        BotCommand(command="admin", description="Admin console"),
        BotCommand(command="stats", description="Statistics"),
        BotCommand(command="users", description="Recent users"),
        BotCommand(command="tickets", description="Recent tickets"),
        BotCommand(command="broadcast", description="Send a broadcast"),
        BotCommand(command="addpoints", description="Add points: /addpoints id amount reason"),
        BotCommand(command="removepoints", description="Remove points: /removepoints id amount reason"),
        BotCommand(command="user", description="User info: /user telegram_id"),
    ]
    await bot.set_my_commands(default_commands, scope=BotCommandScopeDefault())
    for admin_id in settings.admin_id_list:
        try:
            await bot.set_my_commands(
                admin_commands, scope=BotCommandScopeChat(chat_id=admin_id)
            )
        except Exception:
            logger.warning("could_not_set_admin_commands admin_id=%s", admin_id)


async def shutdown(bot: Bot, dp: Dispatcher) -> None:
    logger.info("Bot shutting down")
    await bot.session.close()
