"""/start flow: user registration, referral parsing and entry point routing."""
from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import Message

from app.bot import texts
from app.bot.keyboards.inline import channel_join_keyboard, main_menu_inline
from app.bot.keyboards.reply import main_reply_keyboard
from app.core.logging_config import get_logger
from app.services.referral_service import (
    ReferralRegistration,
    activate_pending_referral,
    parse_start_param,
    register_pending_referral,
)
from app.services.settings_service import KEY_BOT_NAME, get_channels, get_setting

logger = get_logger(__name__)
router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(
    message: Message, command: CommandObject, session, db_user, state: FSMContext
) -> None:
    await state.clear()
    bot_name = await get_setting(session, KEY_BOT_NAME, "Our Bot")

    referrer_telegram_id = parse_start_param(command.args)
    if referrer_telegram_id is not None:
        result = await register_pending_referral(session, db_user, referrer_telegram_id)
        if result == ReferralRegistration.CREATED and db_user.is_verified:
            # The user already completed verification earlier, so the referral
            # can be activated right away.
            await activate_pending_referral(session, db_user)

    if not db_user.is_verified:
        channels = await get_channels(session)
        await message.answer(
            texts.welcome_unverified(bot_name, channels),
            reply_markup=channel_join_keyboard(channels),
            disable_web_page_preview=True,
        )
        return

    await message.answer(
        texts.main_menu_text(bot_name, message.from_user),
        reply_markup=main_menu_inline(),
        disable_web_page_preview=True,
    )
    await message.answer("👇 Quick navigation:", reply_markup=main_reply_keyboard())
