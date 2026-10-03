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
    add_force_paused,
    get_channels,
    get_force_paused,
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

# Per-user channel membership cache: telegram_id -> (missing, cannot_check, ts)
# Small TTL avoids hammering get_chat_member on every click (rate limits were
# causing random false pauses). The chat_member leave handler and the Verify
# callback pop this cache so real changes take effect immediately.
_membership_cache: dict[int, tuple[list, list, float]] = {}
_MEMBERSHIP_TTL = 10.0

# Force-join pause list is persisted in the DB (settings key
# "force_paused_ids") so it survives deploys and restarts. Access is only
# regained through the Verify button, which runs a fresh membership check.


async def _membership_ok(session, bot, telegram_id: int) -> tuple[list, list]:
    """Live check; returns (definitely_missing, cannot_check).

    definitely_missing: Telegram authoritatively reports the user is not in
    the channel — gates and DB-pauses.
    cannot_check: transient API failures (rate limit, timeout) — never gate
    on these; they were causing random false pauses.
    """
    cached = _membership_cache.get(telegram_id)
    now = time.monotonic()
    if cached and now - cached[2] < _MEMBERSHIP_TTL:
        return cached[0], cached[1]

    channels = await get_channels(session)
    missing, cannot = await get_missing_channels(bot, telegram_id, channels)
    _membership_cache[telegram_id] = (missing, cannot, now)
    return missing, cannot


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

            missing, cannot = await _membership_ok(session, event.bot, user.telegram_id)
            paused_ids = await get_force_paused(session)
            if missing and user.telegram_id not in paused_ids:
                # Definitive non-membership: persist the pause so it survives
                # deploys and restarts until the user passes Verify.
                await add_force_paused(session, user.telegram_id)
                paused_ids = paused_ids | {user.telegram_id}
            # Block when definitively missing OR already paused. Transient
            # API errors (cannot) never pause or block on their own.
            if missing or user.telegram_id in paused_ids:
                logger.info(
                    "rejoin_gate_triggered user_tg=%s missing=%s cannot_check=%s",
                    user.telegram_id,
                    [c.get("id") for c in missing],
                    cannot,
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
