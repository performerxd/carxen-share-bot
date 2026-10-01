"""Shared helpers for admin routes: pagination, flash messages, audit shortcut."""
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import RedirectResponse

from app.admin.auth import check_csrf, context, templates
from app.services.audit_service import AuditService
from app.database.session import session_factory


def page_params(request: Request, default_per_page: int = 25) -> tuple[int, int, int]:
    try:
        page = max(1, int(request.query_params.get("page", "1")))
    except ValueError:
        page = 1
    return page, default_per_page, (page - 1) * default_per_page


def render(template_name: str, request: Request, session: dict, **extra):
    return templates.TemplateResponse(request, template_name, context(request, session, **extra))


def redirect_with_flash(url: str, message: str, message_type: str = "success") -> RedirectResponse:
    # All admin sections live under /admin — normalize bare section paths.
    if not url.startswith("/admin"):
        url = f"/admin{url}"
    sep = "&" if "?" in url else "?"
    response = RedirectResponse(f"{url}{sep}flash={quote(message)}&flash_type={message_type}", status_code=303)
    return response


def flash_from_request(request: Request) -> dict:
    message = request.query_params.get("flash", "")
    return {"text": message, "type": request.query_params.get("flash_type", "success")} if message else None


async def audit(action: str, admin_session: dict, **kwargs) -> None:
    async with session_factory() as session:
        await AuditService(session).log(
            action=action,
            admin_id=admin_session.get("username", ""),
            admin_username=admin_session.get("username", ""),
            **kwargs,
        )
        await session.commit()
