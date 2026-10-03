"""Channel verification handler."""
from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, ChatMemberUpdated

from app.bot import texts
from app.bot.handlers.start import send_main_menu
from app.bot.keyboards.inline import CB_VERIFY, channel_join_keyboard
from app.core.logging_config import get_logger
from app.services.settings_service import KEY_BOT_NAME, get_channels, get_setting
from app.services.verification_service import verify_user

logger = get_logger(__name__)
router = Router(name="verification")


@router.callback_query(F.data == CB_VERIFY)
async def cb_verify(callback: CallbackQuery, session, db_user, bot: Bot) -> None:
    from app.services.settings_service import remove_force_paused

    bot_name = await get_setting(session, KEY_BOT_NAME, "Our Bot")
    verified, missing, _activated = await verify_user(session, bot, db_user)

    if verified:
        await remove_force_paused(session, db_user.telegram_id)
        if callback.message:
            try:
                await callback.message.edit_text(texts.verification_success(bot_name))
            except Exception:
                pass
        await send_main_menu(bot, callback.from_user.id, session, callback.from_user)
        await callback.answer()
        return

    if missing:
        await callback.answer("❌ You haven't joined all required channels yet.", show_alert=True)
        if callback.message:
            try:
                await callback.message.edit_reply_markup(reply_markup=channel_join_keyboard(missing))
            except Exception:
                pass
    else:
        # The Telegram API could not check the channel — the bot is almost
        # certainly not an admin in the required channel (or the ID is wrong).
        await callback.answer(
            "⚠️ The bot cannot verify channel membership right now. "
            "The bot owner needs to add the bot as an administrator in the "
            "required channel. Please try again later.",
            show_alert=True,
        )
        logger.warning("verification_unavailable user_tg=%s", db_user.telegram_id)


_MEMBER_STATUSES = {"member", "administrator", "creator"}

# Cache: configured channel id string -> numeric Telegram chat id.
# Leave events always arrive with the numeric id, but channels may be
# configured as @usernames, so we resolve them once and remember.
_numeric_ids: dict[str, int] = {}


async def _find_channel(bot: Bot, channels: list[dict], chat_id: int) -> dict | None:
    """Match an incoming numeric chat id against the configured channels."""
    direct = next((c for c in channels if str(c.get("id")) == str(chat_id)), None)
    if direct:
        return direct
    for c in channels:
        cid = str(c.get("id", ""))
        if not cid.startswith("@"):
            continue
        if cid not in _numeric_ids:
            try:
                chat = await bot.get_chat(cid)
                _numeric_ids[cid] = chat.id
            except Exception:
                continue
        if _numeric_ids.get(cid) == chat_id:
            return c
    return None


@router.chat_member()
async def on_chat_member(update: ChatMemberUpdated, session, bot: Bot) -> None:
    """Instant force-join: when a verified user leaves a required channel,
    pause them in the DB and DM immediately to rejoin."""
    from app.bot.middlewares.user_context import _membership_cache
    from app.services.settings_service import add_force_paused, get_force_paused
    from app.database.repositories.users import UserRepository

    chat_id = update.chat.id
    old_status = getattr(update.old_chat_member, "status", "")
    new_status = getattr(update.new_chat_member, "status", "")

    # Only react to an actual member -> left/kicked transition.
    if old_status not in _MEMBER_STATUSES or new_status in _MEMBER_STATUSES:
        return
    # Ignore bots leaving/kicked (our own admin bot, other bots).
    user_tg = getattr(update.new_chat_member.user, "id", None)
    if user_tg is None or getattr(update.new_chat_member.user, "is_bot", False):
        return

    channels = await get_channels(session)
    required = [c for c in channels if c.get("force", True) and c.get("id")]
    left_channel = await _find_channel(bot, required, chat_id)
    if left_channel is None:
        return

    # Their membership state changed — drop the cached result.
    _membership_cache.pop(user_tg, None)

    # DB-pause only users we know (i.e. they used the bot); non-users have
    # nothing to pause and the gate handles them on first contact anyway.
    repo_user = await UserRepository(session).get_by_telegram_id(user_tg)
    if repo_user is not None and repo_user.is_verified:
        if user_tg not in await get_force_paused(session):
            await add_force_paused(session, user_tg)

    logger.info("member_left_required_channel user_tg=%s channel=%s", user_tg, chat_id)

    try:
        await bot.send_message(
            user_tg,
            texts.rejoin_required([left_channel]),
            reply_markup=channel_join_keyboard(channels),
            disable_web_page_preview=True,
        )
    except Exception as exc:
        logger.warning("rejoin_dm_failed user_tg=%s error=%s", user_tg, type(exc).__name__)
