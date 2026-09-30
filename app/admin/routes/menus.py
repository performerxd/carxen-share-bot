"""Bot menu management (dynamic buttons)."""
from fastapi import APIRouter, Request

from app.admin.auth import AdminSession, check_csrf
from app.admin.deps import audit, flash_from_request, page_params, redirect_with_flash, render
from app.database.repositories.content import ContentRepository, MenuRepository
from app.database.session import session_factory

router = APIRouter(prefix="/menus")


def _parse_int(value: str, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _optional_int(value: str) -> int | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


async def _form_options(session) -> tuple[list, list]:
    contents, _ = await ContentRepository(session).list_all(limit=500)
    menus, _ = await MenuRepository(session).list_all(limit=500)
    return contents, menus


@router.get("")
async def menus_list(request: Request, admin_session: AdminSession):
    page, per_page, offset = page_params(request)
    async with session_factory() as session:
        menus, total = await MenuRepository(session).list_all(limit=per_page, offset=offset)
    total_pages = max(1, (total + per_page - 1) // per_page)
    return render(
        "menus_list.html",
        request,
        admin_session,
        menus=menus,
        total=total,
        page=page,
        total_pages=total_pages,
        flash=flash_from_request(request),
    )


@router.get("/new")
async def menu_new(request: Request, admin_session: AdminSession):
    async with session_factory() as session:
        contents, menus = await _form_options(session)
    return render(
        "menu_form.html",
        request,
        admin_session,
        menu=None,
        contents=contents,
        menus=menus,
        flash=flash_from_request(request),
    )


@router.get("/{item_id}/edit")
async def menu_edit(item_id: int, request: Request, admin_session: AdminSession):
    async with session_factory() as session:
        menu = await MenuRepository(session).get_by_id(item_id)
        if menu is None:
            return redirect_with_flash("/menus", "Menu item not found.", "error")
        contents, menus = await _form_options(session)
    return render(
        "menu_form.html",
        request,
        admin_session,
        menu=menu,
        contents=contents,
        menus=menus,
        flash=flash_from_request(request),
    )


async def _apply_form(session, menu, form) -> None:
    menu.title = str(form.get("title", "")).strip()[:128] or "Untitled"
    menu.emoji = str(form.get("emoji", "")).strip()[:16] or None
    menu.content_id = _optional_int(str(form.get("content_id", "")))
    menu.required_points = max(0, _parse_int(str(form.get("required_points", "0"))))
    parent_id = _optional_int(str(form.get("parent_id", "")))
    if parent_id == menu.id:
        parent_id = None
    menu.parent_id = parent_id
    menu.is_active = str(form.get("is_active", "")) == "on"
    menu.sort_order = _parse_int(str(form.get("sort_order", "0")))
    await session.flush()


@router.post("/new")
async def menu_create(request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    async with session_factory() as session:
        from app.database.models import MenuItem

        menu = MenuItem()
        await _apply_form(session, menu, form)
        session.add(menu)
        await session.commit()
        item_id = menu.id
    await audit("menu_create", admin_session, target_type="menu", target_id=str(item_id), details=menu.title)
    return redirect_with_flash("/menus", "Menu item created.")


@router.post("/{item_id}/edit")
async def menu_update(item_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    async with session_factory() as session:
        menu = await MenuRepository(session).get_by_id(item_id)
        if menu is None:
            return redirect_with_flash("/menus", "Menu item not found.", "error")
        await _apply_form(session, menu, form)
        await session.commit()
    await audit("menu_update", admin_session, target_type="menu", target_id=str(item_id), details=str(form.get("title", "")))
    return redirect_with_flash("/menus", "Menu item updated.")


@router.post("/{item_id}/toggle")
async def menu_toggle(item_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    async with session_factory() as session:
        menu = await MenuRepository(session).get_by_id(item_id)
        if menu is None:
            return redirect_with_flash("/menus", "Menu item not found.", "error")
        menu.is_active = not menu.is_active
        await session.commit()
    await audit("menu_toggle", admin_session, target_type="menu", target_id=str(item_id), details=f"active={menu.is_active}")
    return redirect_with_flash("/menus", "Menu item updated.")


@router.post("/{item_id}/delete")
async def menu_delete(item_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    async with session_factory() as session:
        menu = await MenuRepository(session).get_by_id(item_id)
        if menu is not None:
            await MenuRepository(session).delete(menu)
            await session.commit()
    await audit("menu_delete", admin_session, target_type="menu", target_id=str(item_id))
    return redirect_with_flash("/menus", "Menu item deleted.")
