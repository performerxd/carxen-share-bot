"""Environment & security configuration, editable from the admin panel.

Secrets are stored in the database (app_settings.env.*) — never in the repository.
"""
from fastapi import APIRouter, Request

from app.admin.auth import AdminSession, check_csrf
from app.admin.deps import audit, flash_from_request, redirect_with_flash, render
from app.core.security import hash_password
from app.database.repositories.audit import AuditRepository
from app.database.session import session_factory
from app.services import runtime_config

router = APIRouter(prefix="/system")

LOGIN_ACTIONS = {"login_success", "login_failed", "login_locked", "logout"}


async def _page_data(session) -> tuple[list[dict], list]:
    overridden = await runtime_config.overridden_names(session)
    fields = runtime_config.current_fields()
    for field in fields:
        field["overridden"] = field["name"] in overridden
    logs, _ = await AuditRepository(session).list_logs(limit=300, offset=0)
    login_logs = [entry for entry in logs if entry.action in LOGIN_ACTIONS][:30]
    return fields, login_logs


@router.get("")
async def system_page(request: Request, admin_session: AdminSession):
    async with session_factory() as session:
        fields, login_logs = await _page_data(session)
    return render(
        "system.html",
        request,
        admin_session,
        fields=fields,
        login_logs=login_logs,
        flash=flash_from_request(request),
    )


@router.post("")
async def system_update(request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    restart_required = False
    error: str | None = None
    changed: list[str] = []

    new_password = str(form.get("new_admin_password", ""))
    try:
        async with session_factory() as session:
            for name, meta in runtime_config.FIELDS.items():
                if name == "admin_password_hash":
                    continue
                if meta["type"] == "bool":
                    # Checkboxes send a hidden marker so "unchecked" is distinguishable.
                    if f"{name}__present" not in form:
                        continue
                    raw: object = "true" if name in form else "false"
                elif name in form:
                    raw = str(form.get(name, ""))
                    if meta.get("secret") and str(raw).strip() == "":
                        continue
                else:
                    continue
                await runtime_config.set_override(session, name, raw)
                changed.append(name)
                if name in runtime_config.RESTART_FIELDS:
                    restart_required = True
            if new_password.strip():
                if len(new_password) < 8:
                    raise ValueError("New password must be at least 8 characters.")
                await runtime_config.set_override(
                    session, "admin_password_hash", hash_password(new_password)
                )
                changed.append("admin_password_hash")
            await session.commit()
    except ValueError as exc:
        error = str(exc)
        # Reload env fallbacks so a partial failed edit never leaves memory inconsistent.
        async with session_factory() as session:
            await runtime_config.apply_overrides(session)

    if error:
        return redirect_with_flash("/system", f"Not saved: {error}", "error")
    if changed:
        await audit(
            "system_config_update",
            admin_session,
            details=f"updated: {', '.join(changed)}" + (" (restart required)" if restart_required else ""),
        )
    message = "Configuration saved."
    if restart_required:
        message += " Bot token / mode / webhook changes take effect after restarting the app container."
    return redirect_with_flash("/system", message)


@router.post("/reset")
async def system_reset(request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    name = str(form.get("name", "")).strip()
    if name not in runtime_config.FIELDS:
        return redirect_with_flash("/system", "Unknown setting.", "error")
    async with session_factory() as session:
        await runtime_config.clear_override(session, name)
        await session.commit()
    await audit("system_config_reset", admin_session, details=f"reset to env: {name}")
    message = "Override removed — environment value restored."
    if name in runtime_config.RESTART_FIELDS:
        message += " Restart the app container to apply."
    return redirect_with_flash("/system", message)
