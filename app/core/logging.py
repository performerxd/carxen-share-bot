"""Structured application logging. Never logs tokens or passwords."""
import logging
import sys

from app.core.config import settings

_REDACTED = "REDACTED"
_SENSITIVE_KEYS = ("bot_token", "password", "secret", "token")


class SensitiveDataFilter(logging.Filter):
    """Scrubs obvious secrets out of log lines."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if settings.bot_token and settings.bot_token in message:
            message = message.replace(settings.bot_token, _REDACTED)
        if settings.secret_key and settings.secret_key in message:
            message = message.replace(settings.secret_key, _REDACTED)
        if settings.admin_password and settings.admin_password in message:
            message = message.replace(settings.admin_password, _REDACTED)
        record.msg = message
        record.args = ()
        return True


def setup_logging() -> None:
    level = getattr(logging, settings.log_level.upper(), logging.INFO)

    # Railway's log collector captures stderr (uvicorn/alembic) reliably;
    # stdout lines were being dropped, hiding bot startup errors.
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    handler.addFilter(SensitiveDataFilter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)

    # uvicorn's dictConfig may have disabled loggers created before it ran
    # (disable_existing_loggers); re-enable them and let them propagate to root.
    for obj in list(logging.Logger.manager.loggerDict.values()):
        if isinstance(obj, logging.Logger):
            obj.disabled = False

    # Third-party noise reduction
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    logging.getLogger("aiosqlite").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
