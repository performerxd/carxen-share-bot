"""Channel management: add/remove channels and toggle force-join."""
from fastapi import APIRouter, Request

from app.admin.auth import AdminSession, check_csrf
from app.admin.deps import audit, flash_from_request, redirect_with_flash, render
from app.database.session import session_factory
from app.services import settings_service

router = APIRouter(prefix="/channels")


@router.get("")
async def channels_page(request: Request, admin_session: AdminSession):
    async with session_factory() as session:
        channels = await settings_service.get_channels(session)
    return render(
        "channels.html",
        request,
        admin_session,
        channels=channels,
        flash=flash_from_request(request),
    )


@router.post("/add")
async def add_channel(request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    chat_id = str(form.get("chat_id", "")).strip()
    name = str(form.get("name", "")).strip() or "Channel"
    link = str(form.get("link", "")).strip()
    force = str(form.get("force", "")).strip().lower() in {"on", "true", "1"}
    if not chat_id:
        return redirect_with_flash("/channels", "Channel ID is required.", "error")
    async with session_factory() as session:
        channels = await settings_service.get_channels(session)
        if any(c.get("id") == chat_id for c in channels):
            await session.commit()
            return redirect_with_flash("/channels", "That channel already exists.", "error")
        channels.append({"id": chat_id, "name": name, "link": link, "force": force})
        await settings_service.set_channels(session, channels)
        await session.commit()
    settings_service.invalidate_cache()
    await audit("channel_add", admin_session, details=f"added channel {chat_id} force={force}")
    return redirect_with_flash("/channels", "Channel added.")


@router.post("/delete")
async def delete_channel(request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    chat_id = str(form.get("chat_id", "")).strip()
    async with session_factory() as session:
        channels = await settings_service.get_channels(session)
        channels = [c for c in channels if c.get("id") != chat_id]
        await settings_service.set_channels(session, channels)
        await session.commit()
    settings_service.invalidate_cache()
    await audit("channel_delete", admin_session, details=f"removed channel {chat_id}")
    return redirect_with_flash("/channels", "Channel removed.")


@router.post("/toggle")
async def toggle_force(request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    chat_id = str(form.get("chat_id", "")).strip()
    async with session_factory() as session:
        channels = await settings_service.get_channels(session)
        for c in channels:
            if c.get("id") == chat_id:
                c["force"] = not c.get("force", True)
        await settings_service.set_channels(session, channels)
        await session.commit()
    settings_service.invalidate_cache()
    await audit("channel_toggle", admin_session, details=f"toggled force for {chat_id}")
    return redirect_with_flash("/channels", "Channel updated.")
