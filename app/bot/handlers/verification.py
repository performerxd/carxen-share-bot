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
    bot_name = await get_setting(session, KEY_BOT_NAME, "Our Bot")
    verified, missing, _activated = await verify_user(session, bot, db_user)

    if verified:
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


@router.chat_member()
async def on_chat_member(update: ChatMemberUpdated, session) -> None:
    """Instant force-join: when a verified user leaves a required channel,
    DM them immediately to rejoin instead of waiting for their next action."""
    from app.bot.middlewares.user_context import _membership_cache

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
    # Channel IDs may be numeric (-100...) or @usernames — compare as strings.
    required_ids = {str(c["id"]) for c in channels if c.get("force", True) and c.get("id")}
    if str(chat_id) not in required_ids:
        return

    # Their membership state changed — drop the cached result.
    _membership_cache.pop(user_tg, None)

    left_channel = next((c for c in channels if str(c.get("id")) == str(chat_id)), None)
    name = (left_channel or {}).get("name") or "our private channel"
    logger.info("member_left_required_channel user_tg=%s channel=%s", user_tg, chat_id)

    try:
        await update.get_bot().send_message(
            user_tg,
            texts.rejoin_required([left_channel or {"name": name, "force": True}]),
            reply_markup=channel_join_keyboard(channels),
            disable_web_page_preview=True,
        )
    except Exception as exc:
        logger.warning("rejoin_dm_failed user_tg=%s error=%s", user_tg, type(exc).__name__)
