"""Support ticket flow with FSM and anti-abuse rate limiting."""
from datetime import UTC, datetime

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import texts
from app.bot.filters.custom import IsVerifiedUser
from app.bot.keyboards.inline import CB_SUPPORT_CANCEL, CB_SUPPORT_START, back_to_main_keyboard, support_cancel_keyboard
from app.bot.states.groups import SupportStates
from app.core.config import settings
from app.core.logging_config import get_logger
from app.services.support_service import MAX_OPEN_TICKETS_PER_USER, TICKET_COOLDOWN_SECONDS, SupportService, TicketCreation
from app.database.models import TicketStatus

logger = get_logger(__name__)
router = Router(name="support")
router.callback_query.filter(IsVerifiedUser())
router.message.filter(IsVerifiedUser())

_TYPE_MAP = {
    "photo": "photo",
    "video": "video",
    "document": "document",
    "animation": "animation",
    "audio": "audio",
}


def _extract(message: Message) -> tuple[str | None, str, str | None]:
    if message.text:
        return message.text, "text", None
    for attr, mtype in _TYPE_MAP.items():
        obj = getattr(message, attr, None)
        if obj is not None:
            caption = getattr(message, "caption", None)
            file_id = getattr(obj, "file_id", None)
            return caption, mtype, file_id
    return None, "text", None


async def _notify_admins(bot: Bot, ticket_id: int, name, username, telegram_id, message_text, created: str) -> None:
    targets: set[int] = set(settings.admin_id_list)
    if settings.support_target_id:
        targets.add(settings.support_target_id)
    notification = texts.admin_ticket_notification(
        ticket_id=ticket_id,
        name=name,
        username=username,
        telegram_id=telegram_id,
        message=message_text or "media message",
        created=created,
    )
    for target in targets:
        try:
            await bot.send_message(target, notification, disable_web_page_preview=True)
        except Exception as exc:
            logger.error("admin_notify_failed target=%s error=%s", target, type(exc).__name__)


@router.message(Command("support"))
async def cmd_support(message: Message, state: FSMContext) -> None:
    await state.set_state(SupportStates.waiting_message)
    await message.answer(texts.support_intro(), reply_markup=support_cancel_keyboard())


@router.callback_query(F.data == CB_SUPPORT_START)
async def cb_support_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SupportStates.waiting_message)
    if callback.message:
        await callback.message.answer(texts.support_intro(), reply_markup=support_cancel_keyboard())
    await callback.answer()


@router.callback_query(F.data == CB_SUPPORT_CANCEL, SupportStates.waiting_message)
async def cb_support_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await callback.message.answer("❌ Support request cancelled.", reply_markup=back_to_main_keyboard())
    await callback.answer("Cancelled")


@router.message(SupportStates.waiting_message)
async def support_message(message: Message, state: FSMContext, session, db_user, bot: Bot) -> None:
    text, message_type, file_id = _extract(message)
    service = SupportService(session)
    result, ticket = await service.create_ticket(user=db_user, text=text, message_type=message_type, telegram_file_id=file_id)

    if result == TicketCreation.CREATED and ticket is not None:
        created = (ticket.created_at or datetime.now(UTC)).strftime("%d %B %Y, %H:%M")
        await _notify_admins(
            bot=bot,
            ticket_id=ticket.id,
            name=db_user.full_name,
            username=db_user.display_username,
            telegram_id=db_user.telegram_id,
            message_text=text,
            created=created,
        )
        await state.clear()
        await message.answer(texts.support_received(ticket.id), reply_markup=back_to_main_keyboard())
    elif result == TicketCreation.TOO_MANY_OPEN:
        await state.clear()
        await message.answer(
            texts.support_too_many_open(MAX_OPEN_TICKETS_PER_USER), reply_markup=back_to_main_keyboard()
        )
    elif result == TicketCreation.COOLDOWN:
        await state.clear()
        await message.answer(
            texts.support_cooldown(TICKET_COOLDOWN_SECONDS), reply_markup=back_to_main_keyboard()
        )
    else:
        await message.answer("⚠️ Please send a message (text, photo, video or document).")


@router.message(F.reply_to_message, F.reply_to_message.from_user.is_bot)
async def chat_reply(message: Message, session, db_user, bot: Bot) -> None:
    """User replies directly to an admin DM -> routes to the support inbox.

    Gives the admin panel DM feature a two-way chat: send from the panel,
    user swipes-replies in Telegram, the reply lands with the admins and is
    stored on the user's most recent ticket.
    """
    if message.text and message.text.startswith("/"):
        return
    text, message_type, file_id = _extract(message)
    service = SupportService(session)
    tickets = await service.list_user_tickets(db_user.id)
    ticket = tickets[0] if tickets else None
    if ticket is None or ticket.status == TicketStatus.CLOSED:
        ticket = await service.create_direct_chat_ticket(db_user)
    if ticket is not None:
        await service.add_user_message(
            ticket_id=ticket.id, text=text, message_type=message_type, file_id=file_id
        )
    targets: set[int] = set(settings.admin_id_list)
    if settings.support_target_id:
        targets.add(settings.support_target_id)
    header = (
        f"💬 <b>CHAT REPLY</b> — Ticket #{ticket.id if ticket else '?'}\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"<b>User:</b>\n{db_user.full_name}\n"
        f"{db_user.display_username}\n"
        f"ID: <code>{db_user.telegram_id}</code>\n\n"
        "<b>Reply:</b>\n"
        f"{text or message_type}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<i>Answer via the admin panel → Users → this user → Message user.</i>"
    )
    for target in targets:
        try:
            await bot.send_message(target, header, disable_web_page_preview=True)
        except Exception as exc:
            logger.error("chat_reply_notify_failed target=%s error=%s", target, type(exc).__name__)
    await message.answer("✅ Delivered to the team.", reply_markup=back_to_main_keyboard())
