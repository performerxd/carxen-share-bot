"""Application entry point.

- BOT_MODE=polling  → the bot polls Telegram; the web admin runs alongside it.
- BOT_MODE=webhook  → Telegram pushes updates to /webhook/<secret>; web admin serves them.

`python -m app.main` starts everything; `uvicorn app.main:app` starts the web
process (webhook mode). Set WEBAPP_PORT=0 for a polling-only process.
"""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles

from app.admin.routes import api_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.core.logging_config import get_logger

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

    async def start_polling(self) -> None:
        from app.bot.loader import create_bot, create_dispatcher, set_bot_commands

        self.bot = create_bot()
        self.dp = create_dispatcher()
        me = await self.bot.get_me()
        logger.info("Bot authorized as @%s (polling mode)", me.username)
        await self.bot.delete_webhook(drop_pending_updates=False)
        await set_bot_commands(self.bot)
        self.polling_task = asyncio.create_task(self.dp.start_polling(self.bot))

    async def start_webhook(self) -> None:
        from app.bot.loader import create_bot, create_dispatcher, set_bot_commands

        self.bot = create_bot()
        self.dp = create_dispatcher()
        me = await self.bot.get_me()
        logger.info("Bot authorized as @%s (webhook mode)", me.username)
        await set_bot_commands(self.bot)
        if settings.webhook_url:
            await self.bot.set_webhook(
                url=f"{settings.webhook_url.rstrip('/')}/webhook/{settings.webhook_secret}",
                drop_pending_updates=False,
                secret_token=settings.webhook_secret or None,
            )
            logger.info("Webhook registered at %s", settings.webhook_url)

    async def shutdown(self) -> None:
        if self.polling_task:
            self.polling_task.cancel()
            try:
                await self.polling_task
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
    # Ensure the schema exists before any handler touches the database.
    # Railway runs the Docker CMD directly, so `alembic upgrade head` is not
    # guaranteed to have run before uvicorn starts.
    # Alembic's env.py uses asyncio.run(), which fails inside uvicorn's
    # running loop — execute it in a worker thread with its own loop.
    try:
        await asyncio.to_thread(run_migrations)
    except Exception:
        logger.exception("migration_failed_on_startup")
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
        except Exception:
            logger.exception("bot_startup_failed")
    else:
        logger.warning("BOT_TOKEN not configured - running web admin only")
    yield
    await runtime.shutdown()
    from app.database.session import dispose_engine

    await dispose_engine()
    logger.info("Shutdown complete")


app = FastAPI(title="Telegram Referral Bot", lifespan=lifespan, docs_url=None, redoc_url=None)

app.mount(
    "/admin/static",
    StaticFiles(directory=str(Path(__file__).resolve().parent / "admin" / "static")),
    name="admin_static",
)
app.include_router(api_router)


@app.get("/", include_in_schema=False)
async def root():
    from fastapi.responses import RedirectResponse

    return RedirectResponse("/admin", status_code=307)


@app.get("/health", include_in_schema=False)
async def health():
    return {"status": "ok", "mode": settings.bot_mode}


@app.post("/webhook/{secret}", include_in_schema=False)
async def telegram_webhook(secret: str, request: Request):
    if settings.bot_mode != "webhook":
        raise HTTPException(status_code=404)
    if secret != settings.webhook_secret:
        logger.warning("webhook_rejected_bad_secret")
        raise HTTPException(status_code=403)
    if runtime.bot is None or runtime.dp is None:
        raise HTTPException(status_code=503)
    from aiogram.types import Update

    data = await request.json()
    update = Update.model_validate(data, context={"bot": runtime.bot})
    await runtime.dp.feed_update(runtime.bot, update)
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
