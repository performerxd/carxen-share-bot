"""User management."""
import asyncio
import logging

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from app.admin.auth import AdminSession, check_csrf
from app.admin.deps import audit, flash_from_request, page_params, redirect_with_flash, render
from app.database.models import User
from app.database.repositories.points import PointRepository
from app.database.repositories.referrals import ReferralRepository
from app.database.repositories.users import UserRepository
from app.database.session import session_factory
from app.services.audit_service import AuditService
from app.services.points_service import PointsService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/users")


@router.get("")
async def users_list(request: Request, admin_session: AdminSession):
    page, per_page, offset = page_params(request)
    query = request.query_params.get("q") or None
    async with session_factory() as session:
        users, total = await UserRepository(session).search(
            query=query, limit=per_page, offset=offset
        )
    total_pages = max(1, (total + per_page - 1) // per_page)
    return render(
        "users.html",
        request,
        admin_session,
        users=users,
        total=total,
        page=page,
        total_pages=total_pages,
        query=query or "",
        flash=flash_from_request(request),
    )


@router.get("/{user_id}")
async def user_detail(user_id: int, request: Request, admin_session: AdminSession):
    async with session_factory() as session:
        repo = UserRepository(session)
        user = await repo.get_by_id(user_id)
        if user is None:
            return redirect_with_flash("/users", "User not found.", "error")
        referrals = ReferralRepository(session)
        referred_users = await referrals.referred_users_for(user.id)
        transactions = await PointRepository(session).history_for_user(user.id, limit=50)
    return render(
        "user_detail.html",
        request,
        admin_session,
        user=user,
        referred_users=referred_users,
        transactions=transactions,
        referral_count=len(referred_users),
        flash=flash_from_request(request),
    )


@router.post("/{user_id}/points")
async def adjust_points(user_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    try:
        amount = int(str(form.get("amount", "0")))
    except ValueError:
        amount = 0
    reason = str(form.get("reason", "")).strip() or "Manual adjustment"
    async with session_factory() as session:
        repo = UserRepository(session)
        target = await repo.get_by_id(user_id)
        if target is None:
            return redirect_with_flash("/users", "User not found.", "error")
        service = PointsService(session)
        result = await service.admin_adjust(
            user_id=user_id,
            amount=amount,
            reason=reason,
            admin_label=admin_session.get("username", "admin"),
            audit_log=AuditService(session).log,
        )
        await session.commit()
    if not result.ok:
        return redirect_with_flash(f"/users/{user_id}", result.reason, "error")
    # Notify the user in the bot about the balance change.
    try:
        from app.bot import texts
        from app.main import runtime

        if runtime.bot is not None:
            await runtime.bot.send_message(
                target.telegram_id, texts.points_updated(amount, result.new_balance, reason)
            )
    except Exception:
        pass
    sign = "+" if amount > 0 else ""
    return redirect_with_flash(
        f"/users/{user_id}", f"Points adjusted ({sign}{amount}). New balance: {result.new_balance}"
    )


@router.post("/{user_id}/block")
async def toggle_block(user_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    blocked = str(form.get("blocked", "")) == "1"
    async with session_factory() as session:
        user = await UserRepository(session).get_by_id(user_id)
        if user is not None:
            await UserRepository(session).set_blocked(user, blocked)
            await session.commit()
            await audit(
                "user_block" if blocked else "user_unblock",
                admin_session,
                target_type="user",
                target_id=str(user.telegram_id),
            )
    return redirect_with_flash(f"/users/{user_id}", "User updated.")


@router.post("/{user_id}/verify")
async def toggle_verified(user_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    verified = str(form.get("verified", "")) == "1"
    async with session_factory() as session:
        user = await UserRepository(session).get_by_id(user_id)
        if user is not None:
            await UserRepository(session).set_verified_flag(user, verified)
            await session.commit()
            await audit(
                "user_verify" if verified else "user_unverify",
                admin_session,
                target_type="user",
                target_id=str(user.telegram_id),
            )
    return redirect_with_flash(
        f"/users/{user_id}",
        "User marked verified." if verified else "Verification removed — user must verify again in the bot.",
    )


@router.post("/{user_id}/delete")
async def delete_user(user_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    async with session_factory() as session:
        user = await UserRepository(session).get_by_id(user_id)
        if user is None:
            return redirect_with_flash("/users", "User not found.", "error")
        telegram_id = user.telegram_id
        await UserRepository(session).delete(user)
        await session.commit()
        await audit(
            "user_delete",
            admin_session,
            target_type="user",
            target_id=str(telegram_id),
        )
    return redirect_with_flash("/users", f"User {telegram_id} deleted.")


@router.post("/{user_id}/remind")
async def remind_user(user_id: int, request: Request, admin_session: AdminSession):
    """DM the channel-join screen to one user so they rejoin and verify."""
    import asyncio

    await check_csrf(request, admin_session)
    from app.bot import texts
    from app.bot.keyboards.inline import channel_join_keyboard
    from app.main import runtime
    from app.services.settings_service import KEY_BOT_NAME, get_channels, get_setting

    if runtime.bot is None:
        return redirect_with_flash(f"/users/{user_id}", "Bot is not running.", "error")
    async with session_factory() as session:
        user = await UserRepository(session).get_by_id(user_id)
        if user is None:
            return redirect_with_flash("/users", "User not found.", "error")
        channels = await get_channels(session)
        bot_name = await get_setting(session, KEY_BOT_NAME, "Our Bot")
        text = texts.welcome_unverified(bot_name, channels)
        keyboard = channel_join_keyboard(channels)
        telegram_id = user.telegram_id
    try:
        await runtime.bot.send_message(
            telegram_id, text, reply_markup=keyboard, disable_web_page_preview=True
        )
    except Exception as exc:
        logger.warning(
            "join_reminder_failed user_tg=%s error=%s", telegram_id, type(exc).__name__
        )
        return redirect_with_flash(
            f"/users/{user_id}",
            "Could not deliver — the user may have blocked the bot or never started it.",
            "error",
        )
    await audit(
        "user_join_reminder",
        admin_session,
        target_type="user",
        target_id=str(telegram_id),
    )
    return redirect_with_flash(f"/users/{user_id}", "Join reminder sent.")


@router.post("/{user_id}/message")
async def message_user(user_id: int, request: Request, admin_session: AdminSession):
    """Send a direct DM to one user from the panel (they reply by replying to it)."""
    await check_csrf(request, admin_session)
    form = await request.form()
    text = str(form.get("text", "")).strip()
    if not text:
        return redirect_with_flash(f"/users/{user_id}", "Message is empty.", "error")
    from app.main import runtime

    if runtime.bot is None:
        return redirect_with_flash(f"/users/{user_id}", "Bot is not running.", "error")
    async with session_factory() as session:
        user = await UserRepository(session).get_by_id(user_id)
        if user is None:
            return redirect_with_flash("/users", "User not found.", "error")
        telegram_id = user.telegram_id
    payload = (
        "💬 <b>Message from the team</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"{text}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<i>Reply directly to this message to answer.</i>"
    )
    try:
        await runtime.bot.send_message(telegram_id, payload)
    except Exception as exc:
        logger.warning("admin_dm_failed user_tg=%s error=%s", telegram_id, type(exc).__name__)
        return redirect_with_flash(
            f"/users/{user_id}",
            "Could not deliver — the user may have blocked the bot or never started it.",
            "error",
        )
    await audit(
        "admin_dm",
        admin_session,
        target_type="user",
        target_id=str(telegram_id),
        details=text[:200],
    )
    return redirect_with_flash(f"/users/{user_id}", "Message sent.")


@router.post("/bulk-points")
async def bulk_points(request: Request, admin_session: AdminSession):
    """Add/subtract points for every active user at once."""
    await check_csrf(request, admin_session)
    form = await request.form()
    try:
        amount = int(str(form.get("amount", "0")))
    except ValueError:
        return redirect_with_flash("/users", "Amount must be a number.", "error")
    if amount == 0:
        return redirect_with_flash("/users", "Amount cannot be zero.", "error")
    reason = str(form.get("reason", "")).strip() or "Bulk promotional reward"
    from sqlalchemy import select

    async with session_factory() as session:
        rows = await session.execute(
            select(User.id).where(User.is_blocked.is_(False))
        )
        user_ids = [r[0] for r in rows.all()]
        service = PointsService(session)
        updated = failed = 0
        for uid in user_ids:
            result = await service.admin_adjust(
                user_id=uid,
                amount=amount,
                reason=reason,
                admin_label=admin_session.get("username", "admin"),
            )
            if result.ok:
                updated += 1
            else:
                failed += 1
        await session.commit()
        await audit(
            "users_bulk_points",
            admin_session,
            target_type="user",
            details=f"amount={amount} updated={updated} failed={failed} reason={reason}",
        )
    sign = "+" if amount > 0 else ""
    return redirect_with_flash(
        "/users",
        f"Bulk points {sign}{amount} applied to {updated} users"
        + (f" ({failed} skipped)." if failed else "."),
    )


@router.post("/remind-unverified")
async def remind_unverified(request: Request, admin_session: AdminSession):
    """Bulk DM the channel-join screen to every unverified, unblocked user."""
    await check_csrf(request, admin_session)
    from sqlalchemy import select

    from app.bot import texts
    from app.bot.keyboards.inline import channel_join_keyboard
    from app.main import runtime
    from app.services.settings_service import KEY_BOT_NAME, get_channels, get_setting

    if runtime.bot is None:
        return redirect_with_flash("/users", "Bot is not running.", "error")
    async with session_factory() as session:
        channels = await get_channels(session)
        bot_name = await get_setting(session, KEY_BOT_NAME, "Our Bot")
        text = texts.welcome_unverified(bot_name, channels)
        keyboard = channel_join_keyboard(channels)
        rows = await session.execute(
            select(User.telegram_id).where(
                User.is_verified.is_(False),
                User.is_blocked.is_(False),
            )
        )
        ids = [r[0] for r in rows.all()]

    sent = 0
    reasons: dict[str, int] = {}
    for tid in ids:
        try:
            await runtime.bot.send_message(
                tid, text, reply_markup=keyboard, disable_web_page_preview=True
            )
            sent += 1
        except Exception as exc:
            msg = str(exc).lower()
            if "can't initiate conversation" in msg or "bot was blocked" in msg:
                key = "never started the bot or blocked it"
            elif "retry after" in msg or "too many requests" in msg:
                key = "rate limited (try again shortly)"
            else:
                key = "other: " + str(exc)[:60]
            reasons[key] = reasons.get(key, 0) + 1
        await asyncio.sleep(0.06)  # ~15 msg/s, safely under Telegram limits
    await audit(
        "users_join_reminder_bulk",
        admin_session,
        target_type="user",
        details=f"sent={sent} failed={sum(reasons.values())} {reasons}",
    )
    summary = f"Join reminder sent to {sent} users."
    if reasons:
        failed_detail = "; ".join(f"{v} {k}" for k, v in reasons.items())
        summary += f" Failed: {failed_detail}."
    if sum(reasons.values()) and not sent:
        summary += (
            " Note: Telegram forbids bots from messaging users who never "
            "pressed /start on this bot — those users can only be reached "
            "when they start the bot themselves."
        )
    return redirect_with_flash("/users", summary)
