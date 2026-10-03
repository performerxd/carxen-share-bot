"""Session-level fallback for Premium custom emoji rejections.

If Telegram Premium emoji cannot be used (bot owner has no Premium / invalid
emoji IDs), Telegram rejects the whole send and the bot appears silent. This
middleware catches those rejections and retries once with every premium emoji
removed (plain fallback emoji and uncolored buttons), so messages always go
through.
"""
import re

from aiogram.client.session.middlewares.base import (
    BaseRequestMiddleware,
    NextRequestMiddlewareType,
)
from aiogram import Bot
from aiogram.client.session.base import Response
from aiogram.methods import TelegramMethod
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup
from aiogram.exceptions import TelegramBadRequest

from app.core.logging_config import get_logger

logger = get_logger(__name__)

_TG_EMOJI_RE = re.compile(r"<tg-emoji[^>]*>(.*?)</tg-emoji>", re.DOTALL)

_MARKERS = ("emoji", "custom emoji", "premium", "entity")


def _looks_like_emoji_rejection(message: str) -> bool:
    lowered = message.lower()
    return any(m in lowered for m in _MARKERS)


def _scrub_markup(markup) -> None:
    """Remove icon_custom_emoji_id from every button of a keyboard."""
    if markup is None:
        return
    if not isinstance(markup, (InlineKeyboardMarkup, ReplyKeyboardMarkup)):
        return
    try:
        keyboard = getattr(markup, "keyboard", None)
        if not keyboard:
            return
        for row in keyboard:
            for btn in row:
                if getattr(btn, "icon_custom_emoji_id", None) is not None:
                    btn.icon_custom_emoji_id = None
    except Exception:  # never let the fallback itself break the send
        logger.exception("scrub_markup_failed")


def _scrub_method(method: TelegramMethod) -> None:
    for attr in ("text", "caption"):
        value = getattr(method, attr, None)
        if value and "<tg-emoji" in value:
            setattr(method, attr, _TG_EMOJI_RE.sub(r"\1", value))
    entities = getattr(method, "entities", None)
    if entities:
        method.entities = [e for e in entities if getattr(e, "type", "") != "custom_emoji"]  # type: ignore[attr-defined]
    caption_entities = getattr(method, "caption_entities", None)
    if caption_entities:
        method.caption_entities = [e for e in caption_entities if getattr(e, "type", "") != "custom_emoji"]  # type: ignore[attr-defined]
    _scrub_markup(getattr(method, "reply_markup", None))


class PremiumEmojiFallbackMiddleware(BaseRequestMiddleware):
    async def __call__(  # type: ignore[override]
        self,
        make_request: NextRequestMiddlewareType,
        bot: Bot,
        method: TelegramMethod,
    ) -> Response:
        try:
            return await make_request(bot, method)
        except TelegramBadRequest as exc:
            if not _looks_like_emoji_rejection(str(exc)):
                raise
            logger.warning("premium_emoji_rejected_retrying_plain: %s", exc)
            _scrub_method(method)
            return await make_request(bot, method)
