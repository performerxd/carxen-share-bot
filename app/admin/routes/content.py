"""Content management."""
from fastapi import APIRouter, Form, Request

from app.admin.auth import AdminSession, check_csrf
from app.admin.deps import audit, flash_from_request, page_params, redirect_with_flash, render
from app.database.models import ContentType
from app.database.repositories.content import ContentRepository
from app.database.session import session_factory

router = APIRouter(prefix="/content")


def _parse_int(value: str, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@router.get("")
async def content_list(request: Request, admin_session: AdminSession):
    page, per_page, offset = page_params(request)
    async with session_factory() as session:
        contents, total = await ContentRepository(session).list_all(limit=per_page, offset=offset)
    total_pages = max(1, (total + per_page - 1) // per_page)
    return render(
        "content_list.html",
        request,
        admin_session,
        contents=contents,
        total=total,
        page=page,
        total_pages=total_pages,
        content_types=[t.value for t in ContentType],
        flash=flash_from_request(request),
    )


@router.get("/new")
async def content_new(request: Request, admin_session: AdminSession):
    return render(
        "content_form.html",
        request,
        admin_session,
        content=None,
        content_types=[t.value for t in ContentType],
        flash=flash_from_request(request),
    )


@router.get("/{content_id}/edit")
async def content_edit(content_id: int, request: Request, admin_session: AdminSession):
    async with session_factory() as session:
        content = await ContentRepository(session).get_by_id(content_id)
    if content is None:
        return redirect_with_flash("/content", "Content not found.", "error")
    return render(
        "content_form.html",
        request,
        admin_session,
        content=content,
        content_types=[t.value for t in ContentType],
        flash=flash_from_request(request),
    )


async def _apply_form(session, content, form) -> None:
    content.title = str(form.get("title", "")).strip()[:255] or "Untitled"
    content.description = str(form.get("description", "")).strip() or None
    try:
        content.content_type = ContentType(str(form.get("content_type", "text")))
    except ValueError:
        content.content_type = ContentType.TEXT
    content.telegram_file_id = str(form.get("telegram_file_id", "")).strip() or None
    content.text_content = str(form.get("text_content", "")).strip() or None
    content.caption = str(form.get("caption", "")).strip() or None
    content.required_points = max(0, _parse_int(str(form.get("required_points", "0"))))
    content.is_active = str(form.get("is_active", "")) == "on"
    content.sort_order = _parse_int(str(form.get("sort_order", "0")))
    await session.flush()


@router.post("/new")
async def content_create(request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    async with session_factory() as session:
        from app.database.models import Content

        content = Content()
        await _apply_form(session, content, form)
        session.add(content)
        await session.commit()
        content_id = content.id
    await audit("content_create", admin_session, target_type="content", target_id=str(content_id), details=content.title)
    return redirect_with_flash("/content", "Content created.")


@router.post("/{content_id}/edit")
async def content_update(content_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    async with session_factory() as session:
        repo = ContentRepository(session)
        content = await repo.get_by_id(content_id)
        if content is None:
            return redirect_with_flash("/content", "Content not found.", "error")
        await _apply_form(session, content, form)
        await session.commit()
    await audit("content_update", admin_session, target_type="content", target_id=str(content_id), details=str(form.get("title", "")))
    return redirect_with_flash("/content", "Content updated.")


@router.post("/{content_id}/toggle")
async def content_toggle(content_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    async with session_factory() as session:
        content = await ContentRepository(session).get_by_id(content_id)
        if content is None:
            return redirect_with_flash("/content", "Content not found.", "error")
        content.is_active = not content.is_active
        await session.commit()
    await audit("content_toggle", admin_session, target_type="content", target_id=str(content_id), details=f"active={content.is_active}")
    return redirect_with_flash("/content", "Content updated.")


@router.post("/{content_id}/delete")
async def content_delete(content_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    async with session_factory() as session:
        repo = ContentRepository(session)
        content = await repo.get_by_id(content_id)
        if content is not None:
            await repo.delete(content)
            await session.commit()
    await audit("content_delete", admin_session, target_type="content", target_id=str(content_id))
    return redirect_with_flash("/content", "Content deleted.")
