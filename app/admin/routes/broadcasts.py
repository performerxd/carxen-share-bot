"""Broadcast management."""
import asyncio

from fastapi import APIRouter, Request

from app.admin.auth import AdminSession, check_csrf
from app.admin.deps import audit, flash_from_request, page_params, redirect_with_flash, render
from app.database.models import BroadcastAudience, BroadcastStatus
from app.database.repositories.broadcasts import BroadcastRepository
from app.database.repositories.users import UserRepository
from app.database.session import session_factory
from app.services.telegram_gateway import run_broadcast

router = APIRouter(prefix="/broadcasts")


@router.get("")
async def broadcasts_list(request: Request, admin_session: AdminSession):
    page, per_page, offset = page_params(request)
    async with session_factory() as session:
        broadcasts, total = await BroadcastRepository(session).list_all(limit=per_page, offset=offset)
        totals = await BroadcastRepository(session).totals()
    total_pages = max(1, (total + per_page - 1) // per_page)
    return render(
        "broadcasts.html",
        request,
        admin_session,
        broadcasts=broadcasts,
        totals=totals,
        total=total,
        page=page,
        total_pages=total_pages,
        audiences=[a.value for a in BroadcastAudience],
        flash=flash_from_request(request),
    )


@router.post("")
async def broadcast_create(request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    try:
        audience = BroadcastAudience(str(form.get("audience", "all")))
    except ValueError:
        audience = BroadcastAudience.ALL
    try:
        min_points = max(0, int(str(form.get("min_points", "0"))))
    except ValueError:
        min_points = 0
    content_type = str(form.get("content_type", "text"))
    if content_type not in {"text", "photo", "video", "animation", "document", "audio"}:
        content_type = "text"
    text = str(form.get("text", "")).strip() or None
    file_id = str(form.get("telegram_file_id", "")).strip() or None
    if content_type == "text" and not text:
        return redirect_with_flash("/broadcasts", "Broadcast text is required.", "error")
    if content_type != "text" and not file_id:
        return redirect_with_flash("/broadcasts", "A Telegram file ID is required for media broadcasts.", "error")

    async with session_factory() as session:
        users = UserRepository(session)
        audience_ids = await users.audience_ids(
            verified_only=audience == BroadcastAudience.VERIFIED, min_points=min_points
        )
        repo = BroadcastRepository(session)
        broadcast = await repo.create(
            admin_label=admin_session.get("username", "admin"),
            audience=audience,
            min_points=min_points,
            content_type=content_type,
            text=text,
            telegram_file_id=file_id,
            total=len(audience_ids),
        )
        await session.commit()
        broadcast_id = broadcast.id
    await audit(
        "broadcast_create",
        admin_session,
        target_type="broadcast",
        target_id=str(broadcast_id),
        details=f"audience={audience.value} min_points={min_points} recipients={len(audience_ids)}",
    )
    asyncio.create_task(
        run_broadcast(
            broadcast_id=broadcast_id,
            session_factory=session_factory,
            audience_ids=audience_ids,
            content_type=content_type,
            text=text,
            file_id=file_id,
        )
    )
    return redirect_with_flash(
        "/broadcasts", f"Broadcast queued for {len(audience_ids)} users."
    )
