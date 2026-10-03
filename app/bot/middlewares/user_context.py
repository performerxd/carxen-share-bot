"""Registers/updates the user, enforces block list and maintenance mode."""
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.core.config import settings
from app.core.logging_config import get_logger
from app.bot import texts
from app.bot.keyboards.inline import channel_join_keyboard
from app.services.settings_service import (
    KEY_JOIN_MEDIA_FILE_ID,
    KEY_MAINTENANCE,
    KEY_PREMIUM_EMOJI,
    get_channels,
    get_premium_emoji,
    get_setting,
)
from app.services.user_service import register_or_update

logger = get_logger(__name__)

# In-process cache for the maintenance flag: avoids a DB round-trip per update.
_maintenance_cache: tuple[bool, float] = (False, 0.0)
_MAINTENANCE_TTL = 15.0

# In-process cache for the premium-emoji JSON map.
_emoji_cache: tuple[bool, float] = (False, 0.0)
_EMOJI_TTL = 60.0

# Per-user channel membership cache: telegram_id -> (is_member_everywhere, ts)
# TTL is 0: every feature click re-verifies membership live, so leaving a
# channel blocks access immediately on the very next tap.
_membership_cache: dict[int, tuple[bool, float]] = {}
_MEMBERSHIP_TTL = 0.0

# Users currently paused by the force-join gate. Once a live check finds a
# user out of a required channel they stay paused — across /start, cleared
# chats and new messages — until they pass the Verify button, which runs a
# fresh membership check. This guarantees access is only regained through
# the explicit rejoin + verify step.
_paused_users: set[int] = set()


def mark_paused(telegram_id: int) -> None:
    _paused_users.add(telegram_id)


def unmark_paused(telegram_id: int) -> None:
    _paused_users.discard(telegram_id)


async def _membership_ok(session, bot, telegram_id: int) -> tuple[bool, list[str]]:
    """Cached check that the user is still in every required channel.

    Returns (ok, problems) where problems lists channel names the bot could
    not check. Fail-closed: an uncheckable channel counts as NOT ok, otherwise
    users could keep full access by making the check fail.
    """
    cached = _membership_cache.get(telegram_id)
    now = time.monotonic()
    if cached and now - cached[1] < _MEMBERSHIP_TTL:
        return cached[0], []

    channels = await get_channels(session)
    missing, broken = await get_missing_channels(bot, telegram_id, channels)
    ok = not missing and not broken
    _membership_cache[telegram_id] = (ok, now)
    return ok, broken


class UserContextMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        global _maintenance_cache, _emoji_cache

        session = data.get("session")
        tg_user = data.get("event_from_user")
        if session is None or tg_user is None or tg_user.is_bot:
            return await handler(event, data)

        user = await register_or_update(session, tg_user)
        if user.is_blocked:
            logger.info("blocked_user_attempt telegram_id=%s", tg_user.id)
            return None

        now = time.monotonic()
        if now - _maintenance_cache[1] > _MAINTENANCE_TTL:
            value = (await get_setting(session, KEY_MAINTENANCE, "false")).strip().lower() == "true"
            _maintenance_cache = (value, now)
        maintenance = _maintenance_cache[0]
        if maintenance and tg_user.id not in settings.admin_id_list:
            if isinstance(event, Message):
                await event.answer(texts.MAINTENANCE)
            elif isinstance(event, CallbackQuery):
                await event.answer("🛠 Maintenance in progress. Please try again later.", show_alert=True)
            return None

        # Load premium custom-emoji map (cached) for text rendering.
        now = time.monotonic()
        if now - _emoji_cache[1] > _EMOJI_TTL:
            try:
                mapping = await get_premium_emoji(session)
                texts.configure_premium_emoji(mapping)
                _emoji_cache = (True, now)
            except Exception:
                _emoji_cache = (True, now)  # do not retry every update

        data["db_user"] = user

        # Force-join enforcement AFTER verification: if a verified user left a
        # required channel, gate the whole bot behind a rejoin screen.
        # Only gate real user interactions; service updates like chat_member
        # must flow through untouched.
        if user.is_verified and isinstance(event, (Message, CallbackQuery)):
            if isinstance(event, CallbackQuery) and event.data == "verify":
                # Tapping Verify refreshes the cached membership state.
                _membership_cache.pop(user.telegram_id, None)
                return await handler(event, data)

            ok, broken = await _membership_ok(session, event.bot, user.telegram_id)
            if not ok:
                mark_paused(user.telegram_id)
            if not ok or user.telegram_id in _paused_users:
                logger.info(
                    "rejoin_gate_triggered user_tg=%s broken=%s paused=%s",
                    user.telegram_id,
                    broken,
                    user.telegram_id in _paused_users,
                )
                channels = await get_channels(session)
                text = texts.rejoin_required([c for c in channels if c.get("force", True)])
                keyboard = channel_join_keyboard(channels)
                if isinstance(event, CallbackQuery):
                    # Replace whatever they clicked with the join screen.
                    if event.message:
                        try:
                            await event.message.edit_text(
                                text,
                                reply_markup=keyboard,
                                disable_web_page_preview=True,
                            )
                        except Exception:
                            pass
                    try:
                        await event.answer("You left a required channel — rejoin to continue.")
                    except Exception:
                        pass
                    return None
                # Distinct "paused" screen: text only, no welcome media, so a
                # paused user can never confuse it with the fresh welcome.
                await event.answer(text, reply_markup=keyboard, disable_web_page_preview=True)
                return None

        return await handler(event, data)
