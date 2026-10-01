"""Media sending helper.

Tries the most common media types in order so an admin-provided file ID works
regardless of whether it was a video, GIF, photo or document.
"""
from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, Message

from app.core.logging_config import get_logger

logger = get_logger(__name__)

_SENDERS = (
    ("video", "send_video"),
    ("animation", "send_animation"),
    ("photo", "send_photo"),
    ("document", "send_document"),
    ("audio", "send_audio"),
)


async def send_media(
    bot: Bot,
    chat_id: int,
    file_id: str,
    caption: str | None = None,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> Message | None:
    """Send a file by Telegram file_id, auto-detecting the type by retrying."""
    for label, method in _SENDERS:
        try:
            send = getattr(bot, method)
            kwargs: dict = {}
            if caption:
                kwargs["caption"] = caption
            if reply_markup is not None:
                kwargs["reply_markup"] = reply_markup
            return await send(chat_id, file_id, **kwargs)
        except Exception as exc:
            logger.debug("media_send_try type=%s error=%s", label, type(exc).__name__)
    logger.warning("media_send_all_failed chat_id=%s file_id_prefix=%s", chat_id, file_id[:12])
    return None
