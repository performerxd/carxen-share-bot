"""Fallback handlers: friendly responses for unmatched input and unverified users."""
from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from app.bot import texts
from app.bot.keyboards.inline import channel_join_keyboard
from app.bot.keyboards.reply import main_reply_keyboard
from app.services.settings_service import KEY_BOT_NAME, get_setting

router = Router(name="fallback")


@router.message(F.from_user.is_bot.is_(False))
async def fallback_message(message: Message, session, db_user) -> None:
    if db_user is None or not db_user.is_verified:
        bot_name = await get_setting(session, KEY_BOT_NAME, "Our Bot")
        await message.answer(texts.welcome_unverified(bot_name), reply_markup=channel_join_keyboard())
        return
    await message.answer(
        "🤖 I didn't quite catch that.\n\nUse the buttons below to navigate.",
        reply_markup=main_reply_keyboard(),
    )


@router.callback_query()
async def fallback_callback(callback: CallbackQuery, session, db_user) -> None:
    if db_user is None or not db_user.is_verified:
        await callback.answer("🔒 Please join and verify first.", show_alert=True)
        return
    await callback.answer("⚠️ Unknown action. Please try the menu again.")
