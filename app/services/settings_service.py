"""Admin-editable settings stored in DB with env fallbacks and a short TTL cache."""
import json
import time
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.database.repositories.settings import SettingsRepository

_TTL_SECONDS = 30
_cache: dict[str, tuple[str, float]] = {}

KEY_BOT_NAME = "bot_name"
KEY_WELCOME_TEXT = "welcome_text"
KEY_WELCOME_MEDIA_FILE_ID = "welcome_media_file_id"
KEY_JOIN_MEDIA_FILE_ID = "join_media_file_id"
KEY_HOWTO_TEXT = "howto_text"
KEY_HOWTO_MEDIA_FILE_ID = "howto_media_file_id"
KEY_REFERRAL_REWARD = "referral_reward_points"
KEY_MAINTENANCE = "maintenance_mode"
KEY_SUPPORT_INFO = "support_info"

ENV_FALLBACKS = {
    KEY_REFERRAL_REWARD: lambda: str(settings.referral_reward_points),
    KEY_MAINTENANCE: lambda: "true" if settings.maintenance_mode else "false",
}

DEFAULTS = {
    KEY_BOT_NAME: "Our Bot",
    KEY_WELCOME_TEXT: "Welcome to {bot_name}!\n\nUse the buttons below to explore everything the bot offers.",
    KEY_HOWTO_TEXT: "📖 HOW TO USE\n\nUse the menu below to explore the available features.\n\n1. Browse content in 📚 Content\n2. Earn points by inviting friends via 🎁 Refers\n3. Spend nothing — points unlock premium sections",
    KEY_SUPPORT_INFO: "If you need help, open a support ticket and our team will reply here.",
}


@dataclass(frozen=True)
class BotSettings:
    bot_name: str
    welcome_text: str
    welcome_media_file_id: str | None
    howto_text: str
    howto_media_file_id: str | None
    referral_reward_points: int
    maintenance_mode: bool
    support_info: str


async def get_setting(session: AsyncSession, key: str, default: str = "") -> str:
    cached = _cache.get(key)
    if cached and time.monotonic() - cached[1] < _TTL_SECONDS:
        return cached[0]
    repo = SettingsRepository(session)
    value = await repo.get(key)
    if value is None:
        value = ENV_FALLBACKS.get(key, lambda: "")() or DEFAULTS.get(key, default)
    _cache[key] = (value, time.monotonic())
    return value


async def set_setting(session: AsyncSession, key: str, value: str) -> None:
    await SettingsRepository(session).set(key, value)
    _cache[key] = (value, time.monotonic())


async def load_bot_settings(session: AsyncSession) -> BotSettings:
    bot_name = await get_setting(session, KEY_BOT_NAME, "Our Bot")
    welcome_text = await get_setting(session, KEY_WELCOME_TEXT, DEFAULTS[KEY_WELCOME_TEXT])
    welcome_media = await get_setting(session, KEY_WELCOME_MEDIA_FILE_ID, "")
    howto_text = await get_setting(session, KEY_HOWTO_TEXT, DEFAULTS[KEY_HOWTO_TEXT])
    howto_media = await get_setting(session, KEY_HOWTO_MEDIA_FILE_ID, "")
    reward_raw = await get_setting(session, KEY_REFERRAL_REWARD, "1")
    try:
        reward = max(0, int(reward_raw))
    except ValueError:
        reward = settings.referral_reward_points
    maintenance = (await get_setting(session, KEY_MAINTENANCE, "false")).strip().lower() == "true"
    support_info = await get_setting(session, KEY_SUPPORT_INFO, DEFAULTS[KEY_SUPPORT_INFO])
    return BotSettings(
        bot_name=bot_name,
        welcome_text=welcome_text.replace("{bot_name}", bot_name),
        welcome_media_file_id=welcome_media or None,
        howto_text=howto_text,
        howto_media_file_id=howto_media or None,
        referral_reward_points=reward,
        maintenance_mode=maintenance,
        support_info=support_info,
    )


def invalidate_cache() -> None:
    _cache.clear()


# ---------------- Channel management ----------------

KEY_REQUIRED_CHANNELS = "required_channels"


def _env_channels() -> list[dict]:
    """Channels configured purely via environment variables."""
    channels: list[dict] = []
    if settings.private_channel_id:
        channels.append(
            {
                "id": str(settings.private_channel_id),
                "name": "Private Channel",
                "link": settings.private_channel_invite_link or "",
                "force": True,
            }
        )
    if settings.public_channel_id:
        channels.append(
            {
                "id": str(settings.public_channel_id),
                "name": "Community Channel",
                "link": settings.public_channel_link or "",
                "force": False,
            }
        )
    return channels


async def get_channels(session: AsyncSession) -> list[dict]:
    """Return the channel list managed from the admin panel (env fallback)."""
    raw = (await get_setting(session, KEY_REQUIRED_CHANNELS, "")).strip()
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, list) and all(isinstance(c, dict) and c.get("id") for c in data):
                return data
        except (ValueError, TypeError):
            pass
    return _env_channels()


async def set_channels(session: AsyncSession, channels: list[dict]) -> None:
    await set_setting(session, KEY_REQUIRED_CHANNELS, json.dumps(channels, ensure_ascii=False))


KEY_PREMIUM_EMOJI = "premium_emoji_json"

KEY_FORCE_PAUSED = "force_paused_ids"


async def get_force_paused(session: AsyncSession) -> set[int]:
    """Telegram IDs currently paused by the force-join gate (DB-persisted)."""
    raw = (await get_setting(session, KEY_FORCE_PAUSED, "")).strip()
    if not raw:
        return set()
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return {int(x) for x in data}
    except (ValueError, TypeError):
        pass
    return set()


async def add_force_paused(session: AsyncSession, telegram_id: int) -> None:
    ids = await get_force_paused(session)
    if telegram_id not in ids:
        ids.add(telegram_id)
        await set_setting(session, KEY_FORCE_PAUSED, json.dumps(sorted(ids)))
        await session.commit()


async def remove_force_paused(session: AsyncSession, telegram_id: int) -> None:
    ids = await get_force_paused(session)
    if telegram_id in ids:
        ids.discard(telegram_id)
        await set_setting(session, KEY_FORCE_PAUSED, json.dumps(sorted(ids)))
        await session.commit()


async def get_premium_emoji(session: AsyncSession) -> dict[str, str]:
    """Custom Telegram Premium emoji map: name -> emoji id."""
    raw = (await get_setting(session, KEY_PREMIUM_EMOJI, "")).strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items() if v}
    except (ValueError, TypeError):
        pass
    return {}
