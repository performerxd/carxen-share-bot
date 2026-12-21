"""Application entry point.

- BOT_MODE=polling  → the bot polls Telegram; the web admin runs alongside it.
- BOT_MODE=webhook  → Telegram pushes updates to /webhook/<secret>; web admin serves them.

`python -m app.main` starts everything; `uvicorn app.main:app` starts the web
process (webhook mode). Set WEBAPP_PORT=0 for a polling-only process.
"""
import asyncio
import hmac
import os
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.admin.routes import api_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.core.logging_config import get_logger
from app.core.web_security import (
    MAX_ADMIN_BODY_BYTES,
    STATE_CHANGING_METHODS,
    apply_security_headers,
    origin_allowed,
    origin_debug,
)

setup_logging()
logger = get_logger(__name__)


def run_migrations() -> None:
    """Apply pending Alembic migrations synchronously at startup."""
    alembic_ini = Path(__file__).resolve().parent.parent / "alembic.ini"
    cfg = Config(str(alembic_ini))
    command.upgrade(cfg, "head")


class BotRuntime:
    def __init__(self) -> None:
        self.bot = None
        self.dp = None
        self.polling_task: asyncio.Task | None = None
        self.guard_task: asyncio.Task | None = None
        self.last_update_at: float | None = None
        self.poll_error: str | None = None
        self.updates_received = 0
        self.recent_errors: deque[str] = deque(maxlen=20)

    async def start_polling(self) -> None:
        from app.bot.loader import create_bot, create_dispatcher, set_bot_commands

        self.bot = create_bot()
        self.dp = create_dispatcher()
        me = await self.bot.get_me()
        logger.info("Bot authorized as @%s (polling mode)", me.username)
        await self.bot.delete_webhook(drop_pending_updates=False)
        await set_bot_commands(self.bot)
        self._register_observers()
        self.polling_task = asyncio.create_task(self._polling_supervisor())
        self.polling_task.add_done_callback(self._on_polling_done)
        logger.info("Polling task started")

    async def _polling_supervisor(self) -> None:
        """Keep polling alive: if another bot instance steals getUpdates (409),
        wait and retry so we take over as soon as it stops."""
        # Always pass allowed_updates explicitly: Telegram keeps a sticky
        # per-token filter from the last getUpdates/setWebhook call. A previous
        # (removed) bot instance could have left a restrictive filter that
        # silently withholds message updates from us forever.
        allowed = self.dp.resolve_used_update_types()
        while True:
            try:
                await self.dp.start_polling(self.bot, allowed_updates=allowed)
                logger.info("polling_loop_exited_cleanly")
                return
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.poll_error = f"{type(exc).__name__}: {exc}"
                self.recent_errors.append(self.poll_error)
                logger.error("polling_loop_error: %s - retrying in 5s", self.poll_error)
                await asyncio.sleep(5)

    def _register_observers(self) -> None:
        """Log every incoming update and every handler error."""
        import time as _time

        dp = self.dp

        @dp.update.outer_middleware
        async def _touch(handler, event, data):
            self.last_update_at = _time.time()
            self.updates_received += 1
            logger.info("update_received id=%s", getattr(event, "update_id", "?"))
            return await handler(event, data)

        @dp.errors
        async def _catch(event, exc_info=None):  # type: ignore[no-untyped-def]
            import traceback

            exc = exc_info[1] if exc_info else None
            text = "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__) if exc else "?"
            )
            self.recent_errors.append(text[-800:])
            logger.error("update_failed: %s", text)
            return True

    def _on_polling_done(self, task: asyncio.Task) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            self.poll_error = f"{type(exc).__name__}: {exc}"
            self.recent_errors.append(self.poll_error)
            logger.error("polling_task_died: %s", self.poll_error)
        else:
            logger.info("polling_task_exited")

    async def _webhook_guard(self) -> None:
        """Re-assert our webhook URL every 60s.

        A second deployment running the same bot token (e.g. a leftover
        duplicate Railway project) re-registers the webhook on ITS restarts
        and silently steals updates. This loop steals it back within a
        minute and logs every flip so the duplicate is visible.
        """
        while True:
            try:
                await asyncio.sleep(60)
                if self.bot is None:
                    return
                expected = settings.webhook_url or (
                    f"https://{__import__('os').environ.get('RAILWAY_PUBLIC_DOMAIN', '')}"
                )
                if not expected:
                    return
                expected = f"{expected.rstrip('/')}/webhook/{settings.webhook_secret}"
                info = await self.bot.get_webhook_info()
                current = info.url or ""
                if current and current != expected:
                    logger.warning(
                        "webhook_hijack_detected expected=%s actual=%s - reasserting",
                        expected,
                        current,
                    )
                    self.recent_errors.append(
                        f"webhook stolen by {current} - reasserted"
                    )
                    await self.bot.set_webhook(
                        url=expected,
                        drop_pending_updates=False,
                        allowed_updates=["message", "callback_query", "chat_member"],
                        secret_token=settings.webhook_secret or None,
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("webhook_guard_error: %s", type(exc).__name__)

    async def start_webhook(self) -> None:
        from app.bot.loader import create_bot, create_dispatcher, set_bot_commands

        self.bot = create_bot()
        self.dp = create_dispatcher()
        me = await self.bot.get_me()
        logger.info("Bot authorized as @%s (webhook mode)", me.username)
        self._register_observers()
        await set_bot_commands(self.bot)
        webhook_url = settings.webhook_url
        if not webhook_url:
            # Railway injects the public domain automatically.
            import os

            domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "")
            if domain:
                webhook_url = f"https://{domain}"
        if webhook_url:
            await self.bot.set_webhook(
                url=f"{webhook_url.rstrip('/')}/webhook/{settings.webhook_secret}",
                drop_pending_updates=False,
                allowed_updates=["message", "callback_query", "chat_member"],
                secret_token=settings.webhook_secret or None,
            )
            logger.info("Webhook registered at %s", webhook_url)
            self.guard_task = asyncio.create_task(self._webhook_guard())
        else:
            logger.warning("webhook_mode_without_url - set WEBHOOK_URL or RAILWAY_PUBLIC_DOMAIN")

    async def shutdown(self) -> None:
        for task in (self.guard_task, self.polling_task):
            if task:
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
        if self.dp is not None and self.dp.storage is not None:
            try:
                await self.dp.storage.close()
            except Exception:
                pass
        if self.bot is not None:
            await self.bot.session.close()


runtime = BotRuntime()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # uvicorn's CLI logging config can disable loggers created at import time;
    # re-install the structured handler now so security events are always logged.
    from app.core.logging import setup_logging as _setup_logging

    _setup_logging()
    # Ensure the schema exists before any handler touches the database.
    # Railway runs the Docker CMD directly, so `alembic upgrade head` is not
    # guaranteed to have run before uvicorn starts.
    # Alembic's env.py uses asyncio.run(), which fails inside uvicorn's
    # running loop — execute it in a worker thread with its own loop.
    try:
        await asyncio.to_thread(run_migrations)
    except Exception:
        logger.exception("migration_failed_on_startup")
    # Alembic's env.py calls logging.config.fileConfig(), which resets the root
    # logger to WARNING with its own format; restore the structured app logging.
    _setup_logging()
    # Apply DB-stored environment overrides (editable in the admin panel) before
    # validating configuration or starting the bot.
    try:
        from app.database.session import session_factory
        from app.services import runtime_config

        async with session_factory() as db_session:
            await runtime_config.apply_overrides(db_session)
    except Exception:
        logger.exception("config_overrides_failed_on_startup")
    errors = settings.validate_bot_runtime()
    if errors:
        for error in errors:
            logger.error("config_error: %s", error)
    if settings.bot_token:
        try:
            if settings.bot_mode == "webhook":
                await runtime.start_webhook()
            else:
                await runtime.start_polling()
        except Exception as exc:
            runtime.poll_error = f"startup: {type(exc).__name__}: {exc}"
            logger.exception("bot_startup_failed")
    else:
        runtime.poll_error = "startup: BOT_TOKEN not configured"
        logger.warning("BOT_TOKEN not configured - running web admin only")
    yield
    await runtime.shutdown()
    from app.database.session import dispose_engine

    await dispose_engine()
    logger.info("Shutdown complete")


app = FastAPI(
    title="Telegram Referral Bot",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


async def _debug_guard(request: Request) -> None:
    """Diagnostic endpoints are only reachable by a logged-in admin (or when
    ENABLE_DEBUG_ENDPOINTS=true is set explicitly)."""
    if os.environ.get("ENABLE_DEBUG_ENDPOINTS", "").strip().lower() in {"1", "true", "yes"}:
        return
    from app.admin.auth import get_session

    if await get_session(request) is None:
        raise HTTPException(status_code=404)


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    path = request.url.path
    if request.method in STATE_CHANGING_METHODS:
        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > MAX_ADMIN_BODY_BYTES:
            return JSONResponse({"detail": "Request body too large"}, status_code=413)
        if path.startswith("/admin"):
            # Form posts from browsers always carry Content-Length; rejecting
            # chunked bodies closes the streaming bypass of the size limit.
            if not length.isdigit() and "chunked" in request.headers.get("transfer-encoding", "").lower():
                return JSONResponse({"detail": "Length Required"}, status_code=411)
            if not origin_allowed(request):
                logger.warning("cross_site_request_blocked path=%s %s", path, origin_debug(request))
                return JSONResponse({"detail": "Cross-site request blocked"}, status_code=403)
    response = await call_next(request)
    if "server" in response.headers:
        del response.headers["server"]
    apply_security_headers(response, path)
    return response


app.mount(
    "/admin/static",
    StaticFiles(directory=str(Path(__file__).resolve().parent / "admin" / "static")),
    name="admin_static",
)
app.include_router(api_router)


site_templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "admin" / "templates"))


@app.get("/", include_in_schema=False)
@app.get("/about", include_in_schema=False)
async def root(request: Request):
    return site_templates.TemplateResponse(
        request,
        "landing.html",
        {"request": request, "bot_username": (settings.bot_username or "").lstrip("@")},
    )


@app.get("/health", include_in_schema=False)
async def health():
    return {"status": "ok"}


@app.get("/botinfo", include_in_schema=False)
async def botinfo(request: Request):
    """Diagnostics: is polling alive, when was the last update, last error."""
    await _debug_guard(request)
    import time

    task_alive = runtime.polling_task is not None and not runtime.polling_task.done()

    webhook_info: dict | None = None
    if runtime.bot is not None:
        try:
            wi = await runtime.bot.get_webhook_info()
            webhook_info = {
                "url": wi.url or "",
                "pending_update_count": wi.pending_update_count,
                "allowed_updates": wi.allowed_updates or [],
                "last_error_date": (
                    wi.last_error_date.isoformat() if wi.last_error_date else None
                ),
                "last_error_message": wi.last_error_message or "",
            }
        except Exception as exc:
            webhook_info = {"error": f"{type(exc).__name__}: {exc}"}

    return {
        "build": "webhook-guard-2f9a1c7+",
        "mode": settings.bot_mode,
        "bot_token_configured": bool(settings.bot_token),
        "bot_initialized": runtime.bot is not None,
        "dispatcher_initialized": runtime.dp is not None,
        "polling_task_alive": task_alive,
        "updates_received": runtime.updates_received,
        "last_update_seconds_ago": (
            round(time.time() - runtime.last_update_at) if runtime.last_update_at else None
        ),
        "poll_error": runtime.poll_error,
        "webhook_info": webhook_info,
        "recent_errors": list(runtime.recent_errors)[-5:],
    }


@app.get("/botselftest", include_in_schema=False)
async def botselftest(request: Request):
    """Raw Telegram API probe: who am I, is a webhook set, what does getUpdates return."""
    await _debug_guard(request)
    if runtime.bot is None:
        return {"error": "bot not initialized", "poll_error": runtime.poll_error}
    out: dict = {}
    try:
        me = await runtime.bot.get_me()
        out["me"] = {"id": me.id, "username": me.username}
    except Exception as exc:
        out["me"] = {"error": f"{type(exc).__name__}: {exc}"}
    try:
        wi = await runtime.bot.get_webhook_info()
        out["webhook_url"] = wi.url or ""
    except Exception as exc:
        out["webhook_url"] = f"error: {type(exc).__name__}: {exc}"
    try:
        # Non-blocking peek with an explicit allowed_updates override: Telegram
        # keeps a sticky per-token filter from previous getUpdates calls, which
        # can silently withhold message updates. Passing it explicitly resets it.
        updates = await runtime.bot.get_updates(
            offset=None, timeout=0, allowed_updates=["message", "callback_query"]
        )
        out["get_updates"] = {
            "count": len(updates),
            "update_ids": [u.update_id for u in updates][:10],
            "kinds": [type(u).__name__ for u in updates][:10],
        }
    except Exception as exc:
        out["get_updates"] = {"error": f"{type(exc).__name__}: {exc}"}
    out["updates_received_by_dispatcher"] = runtime.updates_received
    return out


@app.get("/botping", include_in_schema=False)
async def botping(request: Request, user_id: int, text: str = "PING - reply /start to this chat"):
    """Temporary debug: make the bot send a message to a user directly."""
    await _debug_guard(request)
    if runtime.bot is None:
        return {"error": "bot not initialized"}
    try:
        msg = await runtime.bot.send_message(user_id, f"🔧 {text}")
        return {"ok": True, "message_id": msg.message_id, "chat_id": msg.chat.id}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


@app.get("/botchannels", include_in_schema=False)
async def botchannels(request: Request, user_id: int = 0):
    """Diagnostic: show required channel config + live membership check result."""
    await _debug_guard(request)
    if runtime.bot is None:
        return {"error": "bot not initialized"}
    from app.database.session import session_factory
    from app.services.settings_service import get_channels
    from app.services.verification_service import get_missing_channels

    out: dict = {}
    async with session_factory() as session:
        channels = await get_channels(session)
        from app.services.settings_service import get_force_paused

        out["force_paused_ids"] = sorted(await get_force_paused(session))
    out["configured_channels"] = channels
    if user_id:
        missing, broken = await get_missing_channels(runtime.bot, user_id, channels)
        out["missing_for_user"] = [c.get("id") for c in missing]
        out["broken"] = broken
        from app.database.models import User as DbUser
        from sqlalchemy import select

        row = (
            await session.execute(select(DbUser).where(DbUser.telegram_id == user_id))
        ).scalar_one_or_none()
        out["is_verified_in_db"] = bool(row and row.is_verified)
        out["is_blocked"] = bool(row and row.is_blocked)
        out["gate_will_block"] = bool(row and row.is_verified) and bool(missing or broken)
    return out


@app.post("/webhook/{secret}", include_in_schema=False)
async def telegram_webhook(secret: str, request: Request):
    import traceback as _tb

    header_secret = request.headers.get("x-telegram-bot-api-secret-token", "")
    if (
        not settings.webhook_secret
        or not hmac.compare_digest(secret, settings.webhook_secret)
        or not hmac.compare_digest(header_secret, settings.webhook_secret)
    ):
        logger.warning("webhook_rejected_bad_secret")
        raise HTTPException(status_code=403)
    if runtime.bot is None or runtime.dp is None:
        raise HTTPException(status_code=503)
    try:
        from aiogram.types import Update

        data = await request.json()
        runtime.updates_received += 1
        runtime.last_update_at = __import__("time").time()
        update = Update.model_validate(data, context={"bot": runtime.bot})
        await runtime.dp.feed_update(runtime.bot, update)
        return {"ok": True}
    except Exception:
        text = _tb.format_exc()[-800:]
        runtime.recent_errors.append(text)
        logger.error("webhook_update_failed: %s", text)
        # Always 200 so Telegram does not retry-storm; the error is recorded
        # above for /botinfo diagnostics.
        return {"ok": True}


def run() -> None:
    if settings.webapp_port and settings.webapp_port > 0:
        import uvicorn

        uvicorn.run(
            "app.main:app",
            host=settings.webapp_host,
            port=settings.webapp_port,
            reload=False,
            access_log=False,
        )
    else:
        # Polling-only process (no web server).
        async def _poll_only() -> None:
            errors = settings.validate_bot_runtime()
            if errors:
                for error in errors:
                    logger.error("config_error: %s", error)
                return
            await runtime.start_polling()
            try:
                await asyncio.Event().wait()
            finally:
                await runtime.shutdown()

        asyncio.run(_poll_only())


if __name__ == "__main__":
    run()
