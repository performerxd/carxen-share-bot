"""Admin-only bot commands (quick stats and light operations).

The web admin panel remains the primary management experience.
"""
import asyncio

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.filters.custom import IsAdmin
from app.bot.states.groups import AdminBroadcastStates
from app.core.config import settings
from app.core.logging_config import get_logger
from app.database.models import BroadcastAudience
from app.database.repositories.broadcasts import BroadcastRepository
from app.database.repositories.referrals import ReferralRepository
from app.database.repositories.support import SupportRepository
from app.database.repositories.users import UserRepository
from app.services.audit_service import AuditService
from app.services.points_service import PointsService

logger = get_logger(__name__)
router = Router(name="admin")
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())

AUDIENCES = {
    "bc_all": ("all", 0),
    "bc_verified": ("verified", 0),
    "bc_points_5": ("min_points", 5),
    "bc_points_25": ("min_points", 25),
    "bc_points_100": ("min_points", 100),
}


@router.message(Command("admin"))
async def cmd_admin(message: Message, session) -> None:
    users = UserRepository(session)
    support = SupportRepository(session)
    total = await users.count_all()
    verified = await users.count_verified()
    open_tickets = await support.count_by_status()
    await message.answer(
        "🛠 <b>ADMIN CONSOLE</b>\n\n"
        f"Users: <b>{total}</b> (verified: {verified})\n"
        f"Open tickets: <b>{open_tickets}</b>\n\n"
        "Commands:\n/stats /users /tickets /broadcast\n/addpoints /removepoints /user\n\n"
        "For full management open the web admin panel.",
        disable_web_page_preview=True,
    )


@router.message(Command("stats"))
async def cmd_stats(message: Message, session) -> None:
    users = UserRepository(session)
    referrals = ReferralRepository(session)
    support = SupportRepository(session)
    total = await users.count_all()
    verified = await users.count_verified()
    today = await users.count_joined_since(UserRepository.start_of_today())
    week = await users.count_joined_since(UserRepository.start_of_week())
    active_referrals = await referrals.count_all()
    open_tickets = await support.count_by_status()
    await message.answer(
        "📊 <b>STATISTICS</b>\n\n"
        f"Total users: <b>{total}</b>\n"
        f"Verified users: <b>{verified}</b>\n"
        f"Joined today: <b>{today}</b>\n"
        f"Joined this week: <b>{week}</b>\n"
        f"Active referrals: <b>{active_referrals}</b>\n"
        f"Open tickets: <b>{open_tickets}</b>"
    )


@router.message(Command("users"))
async def cmd_users(message: Message, session) -> None:
    users, total = await UserRepository(session).search(limit=10)
    lines = [f"👥 <b>LAST {len(users)} OF {total} USERS</b>\n"]
    for u in users:
        lines.append(
            f"• {u.full_name} {u.display_username or ''} | ID <code>{u.telegram_id}</code> | "
            f"⭐{u.points} | {'✅' if u.is_verified else '❌'}"
        )
    await message.answer("\n".join(lines), disable_web_page_preview=True)


@router.message(Command("tickets"))
async def cmd_tickets(message: Message, session) -> None:
    tickets, total = await SupportRepository(session).search(limit=10)
    if not tickets:
        await message.answer("🎫 No tickets yet.")
        return
    lines = [f"🎫 <b>LAST {len(tickets)} OF {total} TICKETS</b>\n"]
    for t in tickets:
        lines.append(f"• #{t.id} | status: {t.status.value} | user_id {t.user_id}")
    await message.answer("\n".join(lines))


@router.message(Command("user"))
async def cmd_user(message: Message, command: CommandObject, session) -> None:
    if not command.args or not command.args.strip().isdigit():
        await message.answer("Usage: /user telegram_id")
        return
    user = await UserRepository(session).get_by_telegram_id(int(command.args.strip()))
    if user is None:
        await message.answer("User not found.")
        return
    referrals = ReferralRepository(session)
    count = await referrals.count_for_referrer(user.id)
    await message.answer(
        f"👤 <b>{user.full_name}</b> {user.display_username or ''}\n"
        f"ID: <code>{user.telegram_id}</code>\n"
        f"Points: <b>{user.points}</b> | Referrals: <b>{count}</b>\n"
        f"Verified: {'✅' if user.is_verified else '❌'} | Blocked: {'🚫' if user.is_blocked else 'No'}\n"
        f"Registered: {user.created_at:%d %B %Y}"
    )


async def _adjust(message: Message, command: CommandObject, session, sign: int) -> None:
    parts = (command.args or "").split(maxsplit=2)
    if len(parts) < 2 or not parts[0].isdigit() or not parts[1].lstrip("-").isdigit():
        await message.answer("Usage: /addpoints &lt;telegram_id&gt; &lt;amount&gt; [reason]")
        return
    telegram_id = int(parts[0])
    amount = sign * abs(int(parts[1]))
    reason = parts[2] if len(parts) > 2 else "Manual admin adjustment"
    users = UserRepository(session)
    user = await users.get_by_telegram_id(telegram_id)
    if user is None:
        await message.answer("User not found.")
        return
    service = PointsService(session)
    audit = AuditService(session)
    result = await service.admin_adjust(
        user_id=user.id,
        amount=amount,
        reason=reason,
        admin_label=f"tg:{message.from_user.id}",
        audit_log=audit.log,
    )
    if result.ok:
        try:
            from app.bot import texts

            await message.bot.send_message(
                user.telegram_id, texts.points_updated(amount, result.new_balance, reason)
            )
        except Exception:
            pass
        await message.answer(f"✅ Points adjusted. New balance: <b>{result.new_balance}</b>")
    else:
        await message.answer(f"⚠️ {result.reason}")


@router.message(Command("addpoints"))
async def cmd_addpoints(message: Message, command: CommandObject, session) -> None:
    await _adjust(message, command, session, sign=1)


@router.message(Command("removepoints"))
async def cmd_removepoints(message: Message, command: CommandObject, session) -> None:
    await _adjust(message, command, session, sign=-1)


# ---------------- File ID extractor (admin convenience) ----------------

_MEDIA_KINDS = [
    ("video", "VIDEO"),
    ("animation", "ANIMATION (GIF)"),
    ("photo", "PHOTO"),
    ("document", "DOCUMENT"),
    ("audio", "AUDIO"),
    ("voice", "VOICE"),
    ("video_note", "VIDEO NOTE"),
    ("sticker", "STICKER"),
]


@router.message(
    F.video | F.animation | F.photo | F.document | F.audio | F.voice | F.video_note | F.sticker
)
async def media_file_id(message: Message) -> None:
    """Reply with the Telegram file_id of any media an admin sends."""
    for attr, label in _MEDIA_KINDS:
        media = getattr(message, attr, None)
        if media:
            if attr == "photo":
                file_id = media[-1].file_id
            elif attr == "sticker":
                file_id = media.file_id
            else:
                file_id = media.file_id
            await message.answer(
                "🆔 <b>FILE ID</b>\n\n"
                f"Type: <b>{label}</b>\n\n"
                f"<code>{file_id}</code>\n\n"
                "📋 Copy this ID and paste it into the "
                "<b>Telegram File ID</b> field when creating content in the admin panel.",
            )
            return


# ---------------- Broadcast via bot ----------------

@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminBroadcastStates.choosing_audience)
    await message.answer(
        "📢 <b>BROADCAST</b>\n\nChoose the audience:",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🌍 All users", callback_data="bc_all")],
                [InlineKeyboardButton(text="✅ Verified users", callback_data="bc_verified")],
                [InlineKeyboardButton(text="⭐ 5+ points", callback_data="bc_points_5")],
                [InlineKeyboardButton(text="⭐ 25+ points", callback_data="bc_points_25")],
                [InlineKeyboardButton(text="⭐ 100+ points", callback_data="bc_points_100")],
                [InlineKeyboardButton(text="❌ Cancel", callback_data="bc_cancel")],
            ]
        ),
    )


@router.callback_query(F.data == "bc_cancel", AdminBroadcastStates.choosing_audience)
async def bc_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.answer("❌ Broadcast cancelled.")
    await callback.answer()


@router.callback_query(F.data.in_(AUDIENCES.keys()), AdminBroadcastStates.choosing_audience)
async def bc_audience(callback: CallbackQuery, state: FSMContext) -> None:
    audience, min_points = AUDIENCES[callback.data]
    await state.update_data(audience=audience, min_points=min_points)
    await state.set_state(AdminBroadcastStates.waiting_content)
    await callback.message.answer(
        "📨 Now send the broadcast content (text, photo, video, GIF or document).\n\n"
        "Send /cancel to abort."
    )
    await callback.answer()


@router.message(Command("cancel"), AdminBroadcastStates.waiting_content)
async def bc_cancel_cmd(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("❌ Broadcast cancelled.")


@router.message(AdminBroadcastStates.waiting_content)
async def bc_content(message: Message, state: FSMContext, session, bot: Bot) -> None:
    text = message.text or message.caption
    file_id = None
    content_type = "text"
    if message.photo:
        content_type, file_id = "photo", message.photo[-1].file_id
    elif message.video:
        content_type, file_id = "video", message.video.file_id
    elif message.animation:
        content_type, file_id = "animation", message.animation.file_id
    elif message.document:
        content_type, file_id = "document", message.document.file_id
    elif message.audio:
        content_type, file_id = "audio", message.audio.file_id
    if not text and not file_id:
        await message.answer("⚠️ Please send text, photo, video, GIF or document.")
        return

    data = await state.get_data()
    audience = data.get("audience", "all")
    min_points = data.get("min_points", 0)

    users = UserRepository(session)
    audience_ids = await users.audience_ids(
        verified_only=audience == "verified", min_points=min_points
    )
    broadcast_repo = BroadcastRepository(session)
    broadcast = await broadcast_repo.create(
        admin_label=f"tg:{message.from_user.id}",
        audience=BroadcastAudience(audience),
        min_points=min_points,
        content_type=content_type,
        text=text,
        telegram_file_id=file_id,
        total=len(audience_ids),
    )
    await session.commit()

    await state.clear()
    await message.answer(
        f"📤 Broadcast queued for <b>{len(audience_ids)}</b> users.\n"
        "Delivery runs in the background with safe rate limiting."
    )
    from app.services.telegram_gateway import run_broadcast
    from app.database.session import session_factory

    asyncio.create_task(
        run_broadcast(
            broadcast_id=broadcast.id,
            session_factory=session_factory,
            audience_ids=audience_ids,
            content_type=content_type,
            text=text,
            file_id=file_id,
        )
    )
