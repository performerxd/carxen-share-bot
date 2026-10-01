"""Admin-editable non-secret settings."""
from fastapi import APIRouter, Request

from app.admin.auth import AdminSession, check_csrf
from app.admin.deps import audit, flash_from_request, redirect_with_flash, render
from app.database.session import session_factory
from app.services import settings_service

router = APIRouter(prefix="/settings")

EDITABLE_SETTINGS = [
    ("bot_name", "Bot display name", "text"),
    ("join_media_file_id", "Join screen media — Telegram file ID (video recommended, shown BEFORE verification)", "text"),
    ("welcome_text", "Welcome text ({bot_name} placeholder supported)", "textarea"),
    ("welcome_media_file_id", "Welcome media — Telegram file ID (shown AFTER verification)", "text"),
    ("howto_text", "How to Use text", "textarea"),
    ("howto_media_file_id", "How to Use media — Telegram file ID (video recommended)", "text"),
    ("referral_reward_points", "Referral reward (points per successful referral)", "number"),
    ("support_info", "Support information text", "textarea"),
    ("premium_emoji_json", "Premium custom emoji JSON — map names to emoji IDs, e.g. {\"diamond\":\"5368324170671202286\",\"spark\":\"…\",\"rocket\":\"…\",\"basket\":\"…\",\"card\":\"…\",\"gear\":\"…\",\"book\":\"…\",\"gift\":\"…\",\"point_up\":\"…\",\"point_down\":\"…\"} — get an ID by forwarding a Premium emoji message to @idstickerbot. These also become animated icons on the colored buttons (requires the bot owner to have Telegram Premium)", "textarea"),
]


@router.get("")
async def settings_page(request: Request, admin_session: AdminSession):
    async with session_factory() as session:
        current = await settings_service.SettingsRepository(session).all_settings()
    values = {key: current.get(key, "") for key, _, _ in EDITABLE_SETTINGS}
    return render(
        "settings.html",
        request,
        admin_session,
        editable=EDITABLE_SETTINGS,
        values=values,
        flash=flash_from_request(request),
    )


@router.post("")
async def settings_update(request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    async with session_factory() as session:
        for key, _, _ in EDITABLE_SETTINGS:
            if key in form:
                value = str(form.get(key, "")).strip()
                await settings_service.set_setting(session, key, value)
        await session.commit()
    settings_service.invalidate_cache()
    await audit("settings_update", admin_session, details="updated settings")
    return redirect_with_flash("/settings", "Settings saved.")
