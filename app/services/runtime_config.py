"""DB-backed overrides for environment configuration, editable from the admin panel.

Secrets are stored in the ``app_settings`` table (env.* keys), never in the repository.
On startup :func:`apply_overrides` is called so the bot and admin panel use the panel
values; environment variables remain the fallback when an override is absent.
"""
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging_config import get_logger
from app.database.models import AppSetting
from app.database.repositories.settings import SettingsRepository

logger = get_logger(__name__)

PREFIX = "env."

# name -> metadata. attr is the attribute on the cached Settings singleton.
FIELDS: dict[str, dict] = {
    "bot_token": {
        "attr": "bot_token",
        "type": "str",
        "secret": True,
        "label": "BOT_TOKEN",
        "hint": "Telegram bot token from @BotFather. Apply: restart required.",
        "restart": True,
    },
    "bot_username": {
        "attr": "bot_username",
        "type": "str",
        "label": "BOT_USERNAME",
        "hint": "Bot username without @ (used in referral links).",
    },
    "bot_mode": {
        "attr": "bot_mode",
        "type": "choice",
        "choices": ["polling", "webhook"],
        "label": "BOT_MODE",
        "hint": "polling or webhook. Apply: restart required.",
        "restart": True,
    },
    "webhook_url": {
        "attr": "webhook_url",
        "type": "str",
        "label": "WEBHOOK_URL",
        "hint": "Public HTTPS base URL, e.g. https://darkcarxen.nl. Apply: restart required.",
        "restart": True,
    },
    "webhook_secret": {
        "attr": "webhook_secret",
        "type": "str",
        "secret": True,
        "label": "WEBHOOK_SECRET",
        "hint": "Secret path segment for /webhook/<secret>. Apply: restart required.",
        "restart": True,
    },
    "admin_id": {
        "attr": "admin_id",
        "type": "int",
        "label": "ADMIN_ID",
        "hint": "Primary Telegram admin ID (receives security alerts and can use bot admin commands).",
    },
    "admin_ids": {
        "attr": "admin_ids",
        "type": "str",
        "label": "ADMIN_IDS",
        "hint": "Extra Telegram admin IDs, comma separated (e.g. 5405809330,123456789).",
    },
    "support_admin_id": {
        "attr": "support_admin_id",
        "type": "int",
        "label": "SUPPORT_ADMIN_ID",
        "hint": "Telegram ID receiving support tickets (defaults to first admin).",
    },
    "alert_admin_ids": {
        "attr": "alert_admin_ids",
        "type": "str",
        "label": "ALERT_ADMIN_IDS",
        "hint": "Comma-separated Telegram IDs that receive login/security alerts. Empty = all admins.",
    },
    "admin_username": {
        "attr": "admin_username",
        "type": "str",
        "label": "ADMIN_USERNAME",
        "hint": "Admin panel login username.",
    },
    "admin_password_hash": {
        "attr": "admin_password_hash",
        "type": "str",
        "secret": True,
        "label": "ADMIN_PASSWORD_HASH",
        "hint": "Bcrypt hash of the panel password. Set it with the password form below.",
    },
    "login_alerts_enabled": {
        "attr": "login_alerts_enabled",
        "type": "bool",
        "label": "LOGIN_ALERTS_ENABLED",
        "hint": "Send a Telegram alert to admins on panel login and brute-force lockouts.",
    },
    "login_max_attempts": {
        "attr": "login_max_attempts",
        "type": "int",
        "label": "LOGIN_MAX_ATTEMPTS",
        "hint": "Failed panel logins before temporary lockout.",
    },
    "login_lock_seconds": {
        "attr": "login_lock_seconds",
        "type": "int",
        "label": "LOGIN_LOCK_SECONDS",
        "hint": "Lockout duration in seconds.",
    },
    "environment": {
        "attr": "environment",
        "type": "choice",
        "choices": ["production", "development"],
        "label": "ENVIRONMENT",
        "hint": "production enables secure cookies and HSTS. Apply: restart required.",
        "restart": True,
    },
    "redis_url": {
        "attr": "redis_url",
        "type": "str",
        "label": "REDIS_URL",
        "hint": "Redis connection string for FSM storage, e.g. redis://redis:6379/0. Empty falls back to env; restart required.",
        "restart": True,
    },
    "private_channel_id": {
        "attr": "private_channel_id",
        "type": "int",
        "label": "PRIVATE_CHANNEL_ID",
        "hint": "Fallback channel used when no channels are configured on the Channels page (e.g. -1001234567890).",
    },
    "private_channel_invite_link": {
        "attr": "private_channel_invite_link",
        "type": "str",
        "label": "PRIVATE_CHANNEL_INVITE_LINK",
        "hint": "Invite link for the fallback private channel, e.g. https://t.me/+...",
    },
    "public_channel_id": {
        "attr": "public_channel_id",
        "type": "int",
        "label": "PUBLIC_CHANNEL_ID",
        "hint": "Optional public channel ID (informational, never required).",
    },
    "public_channel_link": {
        "attr": "public_channel_link",
        "type": "str",
        "label": "PUBLIC_CHANNEL_LINK",
        "hint": "Optional public channel link.",
    },
}

# Original env-derived values, captured before any DB override is applied.
_DEFAULTS: dict[str, object] = {
    name: getattr(settings, meta["attr"]) for name, meta in FIELDS.items()
}

RESTART_FIELDS = {name for name, meta in FIELDS.items() if meta.get("restart")}


def _coerce(name: str, raw: object) -> object:
    meta = FIELDS[name]
    kind = meta["type"]
    if kind == "bool":
        return str(raw).strip().lower() in {"1", "true", "on", "yes"}
    if kind == "int":
        text = str(raw).strip()
        if text == "":
            return None
        return int(text)
    if kind == "choice":
        text = str(raw).strip().lower()
        if text not in meta["choices"]:
            raise ValueError(f"must be one of: {', '.join(meta['choices'])}")
        return text
    return str(raw).strip()


def _apply_value(name: str, value: object) -> None:
    meta = FIELDS[name]
    if name == "admin_password_hash" and value:
        # A stored hash replaces any plaintext env password.
        settings.admin_password_hash = str(value)
        settings.admin_password = ""
        return
    setattr(settings, meta["attr"], value)
    if name == "admin_id" and value is not None:
        # Keep the typed int in sync so admin_id_list includes it.
        setattr(settings, meta["attr"], int(value))


async def apply_overrides(session: AsyncSession) -> None:
    """Load env.* overrides from the database onto the live settings object."""
    rows = await SettingsRepository(session).all_settings()
    applied = 0
    for key, raw in rows.items():
        if not key.startswith(PREFIX):
            continue
        name = key[len(PREFIX):]
        if name not in FIELDS:
            continue
        try:
            value = _coerce(name, raw)
        except (TypeError, ValueError):
            logger.warning("invalid_config_override key=%s", name)
            continue
        _apply_value(name, value)
        applied += 1
    if applied:
        logger.info("config_overrides_applied count=%s", applied)


async def set_override(session: AsyncSession, name: str, raw: object) -> None:
    if name not in FIELDS:
        raise ValueError("Unknown setting")
    value = _coerce(name, raw)
    # Empty string / None removes the override and restores the env fallback.
    remove = value is None or (isinstance(value, str) and value == "")
    repo = SettingsRepository(session)
    if remove:
        row = await session.get(AppSetting, f"{PREFIX}{name}")
        if row is not None:
            await session.delete(row)
        _apply_value(name, _DEFAULTS.get(name))
    else:
        await repo.set(f"{PREFIX}{name}", "true" if value is True else ("false" if value is False else str(value)))
        _apply_value(name, value)


async def clear_override(session: AsyncSession, name: str) -> None:
    if name not in FIELDS:
        raise ValueError("Unknown setting")
    row = await session.get(AppSetting, f"{PREFIX}{name}")
    if row is not None:
        await session.delete(row)
    _apply_value(name, _DEFAULTS.get(name))


async def overridden_names(session: AsyncSession) -> set[str]:
    rows = await SettingsRepository(session).all_settings()
    out: set[str] = set()
    for key in rows:
        if key.startswith(PREFIX) and key[len(PREFIX):] in FIELDS:
            out.add(key[len(PREFIX):])
    return out


def masked(name: str) -> str:
    meta = FIELDS[name]
    value = getattr(settings, meta["attr"], None)
    if value in (None, "", False) and not meta.get("type") == "bool":
        return ""
    if meta.get("secret"):
        return "•••••••• (set)" if value else ""
    if meta.get("type") == "bool":
        return "true" if value else "false"
    return str(value)


def current_fields() -> list[dict]:
    return [
        {
            "name": name,
            "label": meta["label"],
            "type": meta["type"],
            "secret": bool(meta.get("secret")),
            "hint": meta["hint"],
            "choices": meta.get("choices", []),
            "restart": bool(meta.get("restart")),
            "value": masked(name),
        }
        for name, meta in FIELDS.items()
    ]
