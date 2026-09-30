"""Admin panel session auth (signed cookie) + CSRF protection."""
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path

from app.core.config import settings
from app.core.logging_config import get_logger
from app.core.security import (
    admin_auth_configured,
    create_session_token,
    generate_csrf_token,
    read_session_token,
    verify_admin_password,
    verify_csrf,
)

logger = get_logger(__name__)

SESSION_COOKIE = "admin_session"

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "admin" / "templates"))


def query_string(request, **overrides) -> str:
    from urllib.parse import quote

    params = dict(request.query_params)
    params.update({k: v for k, v in overrides.items() if v is not None})
    return "&".join(f"{k}={quote(str(v))}" for k, v in params.items() if v != "")


templates.env.globals["query_string"] = query_string

router = APIRouter(prefix="/admin", include_in_schema=False)


def _cookie_secure() -> bool:
    return settings.is_production


def get_session(request: Request) -> dict | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return read_session_token(token)


def require_session(request: Request) -> dict:
    session = get_session(request)
    if session is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=303, headers={"Location": "/admin/login"})
    return session


async def check_csrf(request: Request, session: dict) -> None:
    """Validate the CSRF token on POST requests."""
    if request.method in {"POST", "PUT", "DELETE"}:
        form = await request.form()
        provided = form.get("csrf_token")
        expected = session.get("csrf")
        if not expected or not verify_csrf(expected, str(provided) if provided else None):
            from fastapi import HTTPException

            raise HTTPException(status_code=403, detail="Invalid CSRF token")


def login_required(request: Request) -> dict:
    """FastAPI dependency: redirect to login when unauthenticated."""
    session = get_session(request)
    if session is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=303, headers={"Location": "/admin/login"})
    return session


AdminSession = Annotated[dict, Depends(login_required)]


def context(request: Request, session: dict | None = None, **extra) -> dict:
    ctx = {
        "request": request,
        "admin_username": (session or {}).get("username", ""),
        "csrf_token": (session or {}).get("csrf", ""),
        "bot_name": settings.bot_username or "Bot Admin",
        **extra,
    }
    return ctx


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if get_session(request) is not None:
        return RedirectResponse("/admin", status_code=303)
    return templates.TemplateResponse(
        request, "login.html", context(request, error=None)
    )


@router.post("/login")
async def login(request: Request, response: Response):
    if not admin_auth_configured():
        return templates.TemplateResponse(
            request,
            "login.html",
            context(request, error="Admin credentials are not configured. Set ADMIN_PASSWORD or ADMIN_PASSWORD_HASH."),
            status_code=500,
        )
    form = await request.form()
    username = str(form.get("username", ""))
    password = str(form.get("password", ""))
    if username != settings.admin_username or not verify_admin_password(password):
        logger.warning("admin_login_failed username=%s ip=%s", username, request.client.host if request.client else "?")
        return templates.TemplateResponse(
            request,
            "login.html",
            context(request, error="Invalid username or password."),
            status_code=401,
        )
    csrf = generate_csrf_token()
    token = create_session_token({"username": username, "csrf": csrf})
    redirect = RedirectResponse("/admin", status_code=303)
    redirect.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        secure=_cookie_secure(),
        samesite="lax",
        max_age=12 * 60 * 60,
    )
    logger.info("admin_login username=%s ip=%s", username, request.client.host if request.client else "?")
    return redirect


@router.get("/logout")
async def logout():
    redirect = RedirectResponse("/admin/login", status_code=303)
    redirect.delete_cookie(SESSION_COOKIE)
    return redirect
