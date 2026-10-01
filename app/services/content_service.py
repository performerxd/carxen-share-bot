"""Generic content access + delivery service. Handlers must not duplicate this logic."""
import enum
from dataclasses import dataclass

from aiogram import Bot
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging_config import get_logger
from app.database.models import Content, User
from app.database.repositories.content import ContentRepository, MenuRepository

logger = get_logger(__name__)


class AccessResult(str, enum.Enum):
    OK = "ok"
    LOCKED = "locked"
    INACTIVE = "inactive"
    NOT_FOUND = "not_found"


@dataclass
class ContentAccess:
    result: AccessResult
    content: Content | None = None
    required_points: int = 0


def check_content_access(content: Content, user: User) -> ContentAccess:
    if not content.is_active:
        return ContentAccess(AccessResult.INACTIVE, content, content.required_points)
    if user.points < content.required_points:
        return ContentAccess(AccessResult.LOCKED, content, content.required_points)
    return ContentAccess(AccessResult.OK, content, content.required_points)


async def get_content_for_menu_item(
    session: AsyncSession, item_id: int, user: User
) -> tuple[ContentAccess, Content | None, int]:
    """Resolve a menu button to its linked content and effective point requirement."""
    menus = MenuRepository(session)
    item = await menus.get_by_id(item_id)
    if item is None or not item.is_active:
        return ContentAccess(AccessResult.NOT_FOUND, None, 0), None, 0
    effective_required = item.required_points
    if item.content_id:
        contents = ContentRepository(session)
        content = await contents.get_by_id(item.content_id)
        if content is None or not content.is_active:
            return ContentAccess(AccessResult.INACTIVE, None, effective_required), None, effective_required
        effective_required = max(effective_required, content.required_points)
        if user.points < effective_required:
            return (
                ContentAccess(AccessResult.LOCKED, content, effective_required),
                content,
                effective_required,
            )
        return ContentAccess(AccessResult.OK, content, effective_required), content, effective_required
    return ContentAccess(AccessResult.OK, None, effective_required), None, effective_required


async def _schedule_deletion(bot: Bot, chat_id: int, message_id: int, delay: int) -> None:
    import asyncio

    await asyncio.sleep(delay)
    try:
        await bot.delete_message(chat_id, message_id)
    except Exception:
        logger.info("content_autodelete_skipped chat_id=%s message_id=%s", chat_id, message_id)


async def deliver_content(bot: Bot, chat_id: int, content: Content) -> Message | None:
    """Send content in the right Telegram format. Returns the sent message or None.

    Delivered messages self-destruct after CONTENT_TTL_SECONDS with a note
    telling the user to forward the file.
    """
    from app.bot import texts

    text = content.caption or content.text_content
    # Normalize content type so admin-entered values like "Video" or "VIDEO" work.
    ctype = (content.content_type or "text").strip().lower()
    note = "" if ctype == "text" else texts.self_destruct_note()
    try:
        sent: Message | None = None
        if ctype == "text":
            sent = await bot.send_message(chat_id, content.text_content or "")
        elif not content.telegram_file_id:
            logger.warning("content_missing_file_id content_id=%s", content.id)
            sent = await bot.send_message(
                chat_id, content.text_content or content.caption or "⚠️ Content is not available yet."
            )
        else:
            kwargs = {"caption": (text or "") + note} if (text or note) else {}
            if ctype == "photo":
                sent = await bot.send_photo(chat_id, content.telegram_file_id, **kwargs)
            elif ctype == "video":
                sent = await bot.send_video(chat_id, content.telegram_file_id, **kwargs)
            elif ctype == "animation":
                sent = await bot.send_animation(chat_id, content.telegram_file_id, **kwargs)
            elif ctype == "document":
                sent = await bot.send_document(chat_id, content.telegram_file_id, **kwargs)
            elif ctype == "audio":
                sent = await bot.send_audio(chat_id, content.telegram_file_id, **kwargs)
            else:
                logger.error("unknown_content_type content_id=%s type=%s", content.id, content.content_type)
            if sent is not None and note:
                import asyncio

                asyncio.create_task(
                    _schedule_deletion(bot, chat_id, sent.message_id, texts.CONTENT_TTL_SECONDS)
                )
        return sent
    except Exception as exc:
        logger.error(
            "content_delivery_failed content_id=%s type=%s error=%s detail=%s",
            content.id,
            content.content_type,
            type(exc).__name__,
            str(exc)[:200],
        )
        try:
            await bot.send_message(
                chat_id,
                "⚠️ <b>This content could not be delivered.</b>\n\n"
                "The stored media reference appears to be invalid or outdated.\n"
                "Our team has been notified — please try again later.",
            )
        except Exception:
            logger.exception("fallback_message_failed content_id=%s", content.id)
        return None
    return None


def build_locked_text(content: Content, user: User, required_points: int) -> str:
    remaining = max(0, required_points - user.points)
    lines = [
        "🔒 CONTENT LOCKED",
        "",
        f"This content requires:",
        f"⭐ {required_points} point" + ("s" if required_points != 1 else ""),
        "",
        "Your points:",
        f"⭐ {user.points}",
        "",
        "You need:",
        f"⭐ {remaining} more point" + ("s" if remaining != 1 else ""),
        "",
        "Invite more users using your referral link to earn points.",
    ]
    return "\n".join(lines)


def channel_links() -> dict[str, str | None]:
    return {
        "private_invite": settings.private_channel_invite_link or None,
        "public_link": settings.public_channel_link or None,
    }
