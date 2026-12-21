"""Admin panel session auth (signed cookie) + CSRF + login hardening."""
import hashlib
import hmac
import threading
import time
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.logging_config import get_logger
from app.core.security import (
    admin_auth_configured,
    create_session_token,
    generate_csrf_token,
    read_session_token,
    session_version,
    verify_admin_password,
    verify_csrf,
)
from app.core.web_security import (
    client_ip,
    global_limited,
    locked_seconds,
    record_failure,
    request_meta,
    reset_failures,
    sanitize_username,
)
from app.services.security_alerts import (
    notify_login_failed,
    notify_login_locked,
    notify_login_success,
)

logger = get_logger(__name__)

SESSION_COOKIE = "admin_session"
SESSION_MAX_AGE = 12 * 60 * 60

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


def _ua_hash(request: Request) -> str:
    ua = request.headers.get("user-agent", "")
    return hashlib.sha256(ua.encode("utf-8", "replace")).hexdigest()[:32]


# ---------------------------------------------------------------------------
# Server-side session revocation (Redis, with in-process fallback)
# ---------------------------------------------------------------------------

_revoked_mem: dict[str, float] = {}
_revoked_lock = threading.Lock()
_redis_client = None
_revoked_key_prefix = "carxen:revoked:"


def _token_key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()[:40]


async def _get_redis():
    global _redis_client
    if _redis_client is not None:
        return _redis_client
    url = (settings.redis_url or "").strip()
    if not url:
        return None
    try:
        from redis.asyncio import from_url

        _redis_client = from_url(
            url, socket_connect_timeout=0.5, socket_timeout=0.5, decode_responses=True
        )
    except Exception as exc:
        logger.warning("session_revoke_redis_init_failed: %s", type(exc).__name__)
        _redis_client = None
    return _redis_client


async def revoke_session(token: str, ttl: int = SESSION_MAX_AGE) -> None:
    """Invalidate a signed session token server-side until it would expire."""
    key = _token_key(token)
    now = time.time()
    with _revoked_lock:
        _revoked_mem[key] = now + max(1, ttl)
        if len(_revoked_mem) > 5000:
            for k, v in list(_revoked_mem.items()):
                if v <= now:
                    _revoked_mem.pop(k, None)
    r = await _get_redis()
    if r is not None:
        try:
            await r.setex(f"{_revoked_key_prefix}{key}", max(1, int(ttl)), "1")
        except Exception as exc:
            logger.warning("session_revoke_redis_failed: %s", type(exc).__name__)


async def _is_revoked(token: str) -> bool:
    key = _token_key(token)
    now = time.time()
    with _revoked_lock:
        exp = _revoked_mem.get(key)
        if exp is not None:
            if exp > now:
                return True
            _revoked_mem.pop(key, None)
    r = await _get_redis()
    if r is not None:
        try:
            if await r.exists(f"{_revoked_key_prefix}{key}"):
                return True
        except Exception:
            pass
    return False


# ---------------------------------------------------------------------------
# Session access
# ---------------------------------------------------------------------------


async def get_session(request: Request) -> dict | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    if await _is_revoked(token):
        return None
    session = read_session_token(token)
    if session is None:
        return None
    # Session is bound to the browser's User-Agent: a stolen cookie from another
    # device/browser stops working.
    bound = session.get("ua")
    if bound and not hmac.compare_digest(str(bound), _ua_hash(request)):
        logger.warning("admin_session_ua_mismatch ip=%s", client_ip(request))
        return None
    # Password/username changes bump session_version() and kill all older sessions.
    pv = str(session.get("pv") or "")
    if not pv or not hmac.compare_digest(pv, session_version()):
        return None
    return session


async def login_required(request: Request) -> dict:
    """FastAPI dependency: redirect to login when unauthenticated."""
    session = await get_session(request)
    if session is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=303, headers={"Location": "/admin/login"})
    return session


async def require_session(request: Request) -> dict:
    return await login_required(request)


async def check_csrf(request: Request, session: dict) -> None:
    """Validate the CSRF token on POST requests."""
    if request.method in {"POST", "PUT", "DELETE"}:
        form = await request.form()
        provided = form.get("csrf_token")
        expected = session.get("csrf")
        if not expected or not verify_csrf(expected, str(provided) if provided else None):
            from fastapi import HTTPException

            raise HTTPException(status_code=403, detail="Invalid CSRF token")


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


async def _audit_login(action: str, username: str, meta: dict, details: str) -> None:
    """Record a login event in the audit log without ever failing the request."""
    try:
        from app.database.session import session_factory
        from app.services.audit_service import AuditService

        async with session_factory() as db:
            await AuditService(db).log(
                action=action,
                admin_id=username,
                admin_username=username,
                target_type="admin_panel",
                target_id=meta.get("ip", ""),
                details=details,
            )
            await db.commit()
    except Exception as exc:
        logger.warning("login_audit_failed: %s", type(exc).__name__)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if await get_session(request) is not None:
        return RedirectResponse("/admin", status_code=303)
    return templates.TemplateResponse(request, "login.html", context(request, error=None))


@router.post("/login")
async def login(request: Request, response: Response):
    meta = request_meta(request)
    ip = meta["ip"]
    form = await request.form()
    username, username_valid = sanitize_username(str(form.get("username", "")))
    password = str(form.get("password", ""))

    # Global ceiling resets after the window; stops distributed brute force and
    # alert flood even when many different usernames are tried.
    if global_limited():
        logger.warning("admin_login_global_limited ip=%s", ip)
        return templates.TemplateResponse(
            request,
            "login.html",
            context(request, error="Too many failed attempts. Try again in a few minutes."),
            status_code=429,
        )

    locked = locked_seconds(ip, username)

    if not admin_auth_configured():
        return templates.TemplateResponse(
            request,
            "login.html",
            context(request, error="Admin credentials are not configured. Set ADMIN_PASSWORD or ADMIN_PASSWORD_HASH."),
            status_code=500,
        )

    # Credentials are always checked, even while locked: a correct login is
    # allowed through, so nobody can lock the real admin out with bad attempts.
    username_ok = username_valid and hmac.compare_digest(
        username.encode("utf-8"), settings.admin_username.encode("utf-8")
    )
    password_ok = verify_admin_password(password)
    if not username_ok or not password_ok:
        if locked > 0:
            logger.warning("admin_login_rejected_locked ip=%s username=%s", ip, username)
            return templates.TemplateResponse(
                request,
                "login.html",
                context(request, error="Too many failed attempts. Try again later."),
                status_code=429,
            )
        triggered, count = record_failure(ip, username, count_user=username_valid)
        logger.warning(
            "admin_login_failed username=%s ip=%s device=%s count=%s",
            username, ip, meta["device"], count,
        )
        await _audit_login(
            "login_failed",
            username,
            meta,
            f"ip={ip} device={meta['device']} ua={meta['user_agent'][:180]} failures={count} valid_username={username_valid}",
        )
        if triggered:
            notify_login_locked(username, meta, max(1, settings.login_lock_seconds // 60))
        elif count in (1, 3):
            notify_login_failed(username, meta, count)
        remaining_after = locked_seconds(ip, username)
        if remaining_after > 0:
            minutes = max(1, (remaining_after + 59) // 60)
            return templates.TemplateResponse(
                request,
                "login.html",
                context(request, error=f"Too many failed attempts. Try again in {minutes} minute(s)."),
                status_code=429,
            )
        return templates.TemplateResponse(
            request,
            "login.html",
            context(request, error="Invalid username or password."),
            status_code=401,
        )

    reset_failures(ip, username)
    csrf = generate_csrf_token()
    token = create_session_token(
        {
            "username": username,
            "csrf": csrf,
            "ua": _ua_hash(request),
            "pv": session_version(),
            "iat": int(time.time()),
        }
    )
    redirect = RedirectResponse("/admin", status_code=303)
    redirect.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        secure=_cookie_secure(),
        samesite="lax",
        max_age=SESSION_MAX_AGE,
        path="/",
    )
    logger.info("admin_login username=%s ip=%s device=%s", username, ip, meta["device"])
    await _audit_login(
        "login_success",
        username,
        meta,
        f"ip={ip} device={meta['device']} ua={meta['user_agent'][:180]}",
    )
    notify_login_success(username, meta)
    return redirect


@router.post("/logout")
async def logout(request: Request):
    session = await get_session(request)
    if session is not None:
        await check_csrf(request, session)
        token = request.cookies.get(SESSION_COOKIE)
        if token:
            await revoke_session(token, SESSION_MAX_AGE)
        meta = request_meta(request)
        await _audit_login(
            "logout",
            session.get("username", ""),
            meta,
            f"ip={meta['ip']} device={meta['device']}",
        )
    redirect = RedirectResponse("/admin/login", status_code=303)
    redirect.delete_cookie(SESSION_COOKIE, path="/")
    return redirect
