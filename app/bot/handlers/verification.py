"""Channel verification handler."""
from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from app.bot import texts
from app.bot.keyboards.inline import CB_VERIFY, channel_join_keyboard, main_menu_inline
from app.bot.keyboards.reply import main_reply_keyboard
from app.core.logging_config import get_logger
from app.services.settings_service import KEY_BOT_NAME, get_setting
from app.services.verification_service import MembershipStatus, verify_user

logger = get_logger(__name__)
router = Router(name="verification")


@router.callback_query(F.data == CB_VERIFY)
async def cb_verify(callback: CallbackQuery, session, db_user, bot: Bot) -> None:
    bot_name = await get_setting(session, KEY_BOT_NAME, "Our Bot")
    verified, outcome, _ = await verify_user(session, bot, db_user)

    if verified:
        if callback.message:
            try:
                await callback.message.edit_text(texts.verification_success(bot_name))
            except Exception:
                pass
        await callback.message.answer(
            texts.main_menu_text(bot_name, callback.from_user),
            reply_markup=main_menu_inline(),
            disable_web_page_preview=True,
        )
        await callback.message.answer("👇 Quick navigation:", reply_markup=main_reply_keyboard())
        await callback.answer()
        return

    if outcome.status == MembershipStatus.NOT_MEMBER:
        await callback.answer(texts.not_member().replace("❌", "").strip(), show_alert=True)
        if callback.message:
            try:
                await callback.message.edit_reply_markup(reply_markup=channel_join_keyboard())
            except Exception:
                pass
    else:
        await callback.answer("⚠️ Verification unavailable right now. Please try again shortly.", show_alert=True)
        logger.warning(
            "verification_unavailable user_tg=%s detail=%s", db_user.telegram_id, outcome.detail
        )
