"""Private-channel verification logic. Membership is always checked via the Telegram API."""
import asyncio
import enum

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging_config import get_logger
from app.database.models import User
from app.database.repositories.users import UserRepository
from app.services.referral_service import ReferralActivation, activate_pending_referral
from app.services.settings_service import get_channels

logger = get_logger(__name__)

_MEMBER_STATUSES = {"member", "administrator", "creator"}

# Telegram errors that DEFINITIVELY mean "this user is not a member".
_NONMEMBER_MARKERS = ("participant id invalid", "participant not found", "user not found")


class MembershipStatus(str, enum.Enum):
    MEMBER = "member"
    NOT_MEMBER = "not_member"
    CANNOT_CHECK = "cannot_check"


class VerificationOutcome:
    __slots__ = ("status", "detail")

    def __init__(self, status: MembershipStatus, detail: str = "") -> None:
        self.status = status
        self.detail = detail

    @property
    def is_member(self) -> bool:
        return self.status == MembershipStatus.MEMBER


async def _get_member_status(bot: Bot, chat_id, user_id: int) -> MembershipStatus:
    """Definitive membership check with one retry on transient failures.

    - MEMBER: Telegram returned a member-like status.
    - NOT_MEMBER: status left/kicked, or Telegram explicitly says the user is
      not a participant. These are authoritative and safe to gate on.
    - CANNOT_CHECK: rate limits, timeouts, broken channel config. Never gate
      on these — failing open avoids random pauses from API hiccups.
    """
    for attempt in range(2):
        try:
            member = await bot.get_chat_member(chat_id=chat_id, user_id=user_id)
            status = getattr(member, "status", "")
            return (
                MembershipStatus.MEMBER
                if status in _MEMBER_STATUSES
                else MembershipStatus.NOT_MEMBER
            )
        except TelegramRetryAfter as exc:
            if attempt == 0:
                await asyncio.sleep(min(exc.retry_after, 5) + 0.2)
                continue
            logger.warning("membership_rate_limited channel=%s", chat_id)
            return MembershipStatus.CANNOT_CHECK
        except (TelegramBadRequest, TelegramForbiddenError) as exc:
            msg = str(exc).lower()
            if any(m in msg for m in _NONMEMBER_MARKERS):
                return MembershipStatus.NOT_MEMBER
            logger.warning(
                "membership_check_failed channel=%s error=%s detail=%s",
                chat_id,
                type(exc).__name__,
                str(exc)[:160],
            )
            return MembershipStatus.CANNOT_CHECK
        except Exception as exc:
            if attempt == 0:
                await asyncio.sleep(0.4)
                continue
            logger.warning(
                "membership_check_failed channel=%s error=%s detail=%s",
                chat_id,
                type(exc).__name__,
                str(exc)[:160],
            )
            return MembershipStatus.CANNOT_CHECK
    return MembershipStatus.CANNOT_CHECK


async def get_missing_channels(
    bot: Bot, telegram_id: int, channels: list[dict]
) -> tuple[list[dict], list[str]]:
    """Check every forced channel; return (definitely_missing, cannot_check).

    definitely_missing: channels where Telegram authoritatively reports the
    user is not a member — safe to gate on.
    cannot_check: channels the bot could not check (rate limit, timeout,
    broken config) — logged for the admin; the continuous gate must NOT
    pause users based on these.
    """
    missing: list[dict] = []
    cannot_check: list[str] = []
    for ch in channels:
        if not ch.get("force", True) or not ch.get("id"):
            continue
        status = await _get_member_status(bot, ch["id"], telegram_id)
        if status is MembershipStatus.NOT_MEMBER:
            missing.append(ch)
        elif status is MembershipStatus.CANNOT_CHECK:
            cannot_check.append(str(ch.get("name") or ch["id"]))
    return missing, cannot_check


async def verify_user(
    session: AsyncSession, bot: Bot, user: User
) -> tuple[bool, list[dict], bool]:
    """Verify the user against all forced channels; on success mark verified.

    Returns (verified, missing_channels, referral_activated).
    """
    channels = await get_channels(session)
    missing, broken = await get_missing_channels(bot, user.telegram_id, channels)
    if missing or broken:
        # Initial verification is strict: if the Telegram API check fails
        # (broken channel config), the user is denied rather than trusted.
        logger.info(
            "verification_denied user_tg=%s missing=%s broken=%s",
            user.telegram_id,
            [c.get("id") for c in missing],
            broken,
        )
        return False, missing or [{}], False

    users = UserRepository(session)
    await users.set_verified(user)
    activation = await activate_pending_referral(session, user)
    logger.info(
        "verification_success user_tg=%s referral=%s",
        user.telegram_id,
        activation.value,
    )
    return True, [], activation == ReferralActivation.ACTIVATED
