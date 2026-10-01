"""/start flow: user registration, referral parsing and entry point routing."""
from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import Message

from app.bot import texts
from app.bot.keyboards.inline import channel_join_keyboard, main_menu_inline
from app.bot.keyboards.reply import main_reply_keyboard
from app.bot.media import send_media
from app.core.logging_config import get_logger
from app.services.referral_service import (
    ReferralRegistration,
    activate_pending_referral,
    parse_start_param,
    register_pending_referral,
)
from app.services.settings_service import (
    KEY_BOT_NAME,
    KEY_JOIN_MEDIA_FILE_ID,
    KEY_WELCOME_MEDIA_FILE_ID,
    get_channels,
    get_setting,
)

logger = get_logger(__name__)
router = Router(name="start")


async def send_main_menu(bot, chat_id: int, session, tg_user) -> None:
    """Verified-entry screen: welcome media (if configured) + main menu."""
    bot_name = await get_setting(session, KEY_BOT_NAME, "Our Bot")
    welcome_media = await get_setting(session, KEY_WELCOME_MEDIA_FILE_ID, "")
    caption = texts.main_menu_text(bot_name, tg_user)
    if welcome_media:
        sent = await send_media(
            bot, chat_id, welcome_media, caption=caption,
            reply_markup=main_menu_inline(),
        )
        if sent is not None:
            await bot.send_message(chat_id, "👇 Quick navigation:", reply_markup=main_reply_keyboard())
            return
    await bot.send_message(
        chat_id, caption, reply_markup=main_menu_inline(), disable_web_page_preview=True,
    )
    await bot.send_message(chat_id, "👇 Quick navigation:", reply_markup=main_reply_keyboard())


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
        caption = texts.welcome_unverified(bot_name, channels)
        join_media = await get_setting(session, KEY_JOIN_MEDIA_FILE_ID, "")
        if join_media:
            sent = await send_media(
                message.bot, message.chat.id, join_media, caption=caption,
                reply_markup=channel_join_keyboard(channels),
            )
            if sent is not None:
                return
        await message.answer(
            caption,
            reply_markup=channel_join_keyboard(channels),
            disable_web_page_preview=True,
        )
        return

    # Verified: welcome media (if configured) + main menu.
    await send_main_menu(message.bot, message.chat.id, session, message.from_user)
