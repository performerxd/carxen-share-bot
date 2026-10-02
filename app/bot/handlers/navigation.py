"""Main navigation: main menu, dynamic content menu, profile, referrals, how-to, fallbacks."""
from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from app.bot.filters.custom import IsVerifiedUser

from app.bot import texts
from app.bot.keyboards.inline import (
    CB_BACK_CONTENT,
    CB_CONTENT_MENU,
    CB_HOWTO,
    CB_MAIN_MENU,
    CB_MENU_ITEM,
    CB_PROFILE,
    CB_REFERS,
    after_content_keyboard,
    back_to_main_keyboard,
    content_menu_keyboard,
    locked_content_keyboard,
    main_menu_inline,
    profile_keyboard,
    referral_keyboard,
)
from app.bot.keyboards.reply import (
    BTN_CONTENT,
    BTN_HOWTO,
    BTN_MAIN_MENU,
    BTN_PROFILE,
    BTN_REFERS,
    main_reply_keyboard,
)
from app.core.config import settings
from app.core.logging_config import get_logger
from app.database.repositories.content import MenuRepository
from app.database.repositories.referrals import ReferralRepository
from app.services.content_service import (
    AccessResult,
    build_locked_text,
    deliver_content,
    get_content_for_menu_item,
)
from app.services.settings_service import KEY_BOT_NAME, KEY_HOWTO_MEDIA_FILE_ID, KEY_HOWTO_TEXT, get_setting
from app.services.user_service import build_referral_link

logger = get_logger(__name__)
router = Router(name="navigation")
# Protected area: only verified users pass; unverified users are handled by the fallback router.
router.message.filter(IsVerifiedUser())
router.callback_query.filter(IsVerifiedUser())


async def show_main_interface(message: Message, session, tg_user) -> None:
    bot_name = await get_setting(session, KEY_BOT_NAME, "Our Bot")
    await message.answer(
        texts.main_menu_text(bot_name, tg_user),
        reply_markup=main_menu_inline(),
        disable_web_page_preview=True,
    )
    await message.answer(texts.quick_nav(), reply_markup=main_reply_keyboard())


async def _send_howto(chat_id: int, session, bot) -> None:
    howto_text = await get_setting(session, KEY_HOWTO_TEXT, texts.how_to_use_text())
    media_file_id = await get_setting(session, KEY_HOWTO_MEDIA_FILE_ID, "")
    if media_file_id:
        from app.bot.media import send_media

        sent = await send_media(bot, chat_id, media_file_id, caption=howto_text)
        if sent is None:
            logger.warning("howto_media_send_failed, falling back to text")
            await bot.send_message(chat_id, howto_text)
    else:
        await bot.send_message(chat_id, howto_text)
    await bot.send_message(chat_id, f"{texts.pe('point_down', '👇')} Use the menu below:", reply_markup=after_content_keyboard())


async def _send_profile(target_message: Message, session, db_user) -> None:
    referrals = ReferralRepository(session)
    referral_count = await referrals.count_for_referrer(db_user.id)
    link = build_referral_link(db_user, settings.bot_username)
    created = db_user.created_at.strftime("%d %B %Y") if db_user.created_at else "—"
    await target_message.answer(
        texts.profile_text(
            name=db_user.full_name,
            username=db_user.display_username,
            telegram_id=db_user.telegram_id,
            referral_count=referral_count,
            points=db_user.points,
            referral_link=link,
            verified=db_user.is_verified,
            registered_at=created,
        ),
        reply_markup=profile_keyboard(),
        disable_web_page_preview=True,
    )


async def _send_referral_screen(target_message: Message, session, db_user) -> None:
    referrals = ReferralRepository(session)
    referral_count = await referrals.count_for_referrer(db_user.id)
    reward_raw = await get_setting(session, "referral_reward_points", "1")
    try:
        reward = int(reward_raw)
    except ValueError:
        reward = 1
    link = build_referral_link(db_user, settings.bot_username)
    await target_message.answer(
        texts.referral_text(
            points=db_user.points,
            referral_count=referral_count,
            reward=reward,
            referral_link=link,
        ),
        reply_markup=referral_keyboard(link),
        disable_web_page_preview=True,
    )


async def _send_content_menu(target_message: Message, session, db_user) -> None:
    menus = MenuRepository(session)
    items = await menus.top_level_active()
    if not items:
        await target_message.answer(
            "📚 The content menu is empty right now.\n\nPlease check back soon!",
            reply_markup=back_to_main_keyboard(),
        )
        return
    await target_message.answer(
        texts.content_menu_title(),
        reply_markup=content_menu_keyboard(items, db_user),
    )


# ---------- Callback handlers ----------

@router.callback_query(F.data == CB_MAIN_MENU)
async def cb_main_menu(callback: CallbackQuery, session, db_user) -> None:
    if callback.message:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await show_main_interface(callback.message, session, callback.from_user)
    await callback.answer()


@router.callback_query(F.data.in_({CB_CONTENT_MENU, CB_BACK_CONTENT}))
async def cb_content_menu(callback: CallbackQuery, session, db_user) -> None:
    if callback.message:
        await _send_content_menu(callback.message, session, db_user)
    await callback.answer()


@router.callback_query(F.data == CB_HOWTO)
async def cb_howto(callback: CallbackQuery, session, bot) -> None:
    if callback.message:
        await _send_howto(callback.message.chat.id, session, bot)
    await callback.answer()


@router.callback_query(F.data == CB_PROFILE)
async def cb_profile(callback: CallbackQuery, session, db_user) -> None:
    if callback.message:
        await _send_profile(callback.message, session, db_user)
    await callback.answer()


@router.callback_query(F.data == CB_REFERS)
async def cb_refers(callback: CallbackQuery, session, db_user) -> None:
    if callback.message:
        await _send_referral_screen(callback.message, session, db_user)
    await callback.answer()


@router.callback_query(F.data.startswith(CB_MENU_ITEM))
async def cb_menu_item(callback: CallbackQuery, session, db_user, bot) -> None:
    raw = callback.data.removeprefix(CB_MENU_ITEM) if callback.data else ""
    if not raw.isdigit():
        await callback.answer("⚠️ Invalid selection.")
        return
    item_id = int(raw)
    access, content, required = await get_content_for_menu_item(session, item_id, db_user)
    message = callback.message
    if message is None:
        await callback.answer()
        return

    if access.result == AccessResult.NOT_FOUND or access.result == AccessResult.INACTIVE:
        await callback.answer("⚠️ This section is currently unavailable.", show_alert=True)
        return

    if access.result == AccessResult.LOCKED and content is not None:
        remaining = max(0, required - db_user.points)
        await message.answer(
            texts.locked_content(required=required, current=db_user.points, remaining=remaining),
            reply_markup=locked_content_keyboard(),
        )
        await callback.answer()
        return

    # Free / unlocked: deliver linked content or show submenu
    children = await MenuRepository(session).children_active(item_id)
    if children:
        from app.bot.keyboards.inline import InlineKeyboardMarkup, InlineKeyboardButton

        rows = [
            [
                InlineKeyboardButton(
                    text=f"{child.emoji or '•'} {child.title}", callback_data=f"{CB_MENU_ITEM}{child.id}"
                )
            ]
            for child in children
        ]
        rows.append([InlineKeyboardButton(text="⬅️ Back", callback_data=CB_CONTENT_MENU)])
        await message.answer("📚 Choose a section:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        await callback.answer()
        return

    if content is not None:
        delivered = await deliver_content(bot, message.chat.id, content)
        if delivered is not None:
            await message.answer(f"{texts.pe('point_down', '👇')} Where to next?", reply_markup=after_content_keyboard())
        await callback.answer()
        return

    await callback.answer("⚠️ Nothing is attached to this section yet.", show_alert=True)


# ---------- Reply-keyboard handlers ----------

@router.message(F.text == BTN_CONTENT)
async def btn_content(message: Message, session, db_user) -> None:
    await _send_content_menu(message, session, db_user)


@router.message(F.text == BTN_PROFILE)
async def btn_profile(message: Message, session, db_user) -> None:
    await _send_profile(message, session, db_user)


@router.message(F.text == BTN_REFERS)
async def btn_refers(message: Message, session, db_user) -> None:
    await _send_referral_screen(message, session, db_user)


@router.message(F.text == BTN_HOWTO)
async def btn_howto(message: Message, session, db_user, bot) -> None:
    await _send_howto(message.chat.id, session, bot)


@router.message(F.text == BTN_MAIN_MENU)
async def btn_main_menu(message: Message, session, db_user) -> None:
    await show_main_interface(message, session, message.from_user)
