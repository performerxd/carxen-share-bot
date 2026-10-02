"""Private-channel verification logic. Membership is always checked via the Telegram API."""
import enum

from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging_config import get_logger
from app.database.models import User
from app.database.repositories.users import UserRepository
from app.services.referral_service import ReferralActivation, activate_pending_referral
from app.services.settings_service import get_channels

logger = get_logger(__name__)

_MEMBER_STATUSES = {"member", "administrator", "creator"}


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


async def get_missing_channels(
    bot: Bot, telegram_id: int, channels: list[dict]
) -> tuple[list[dict], list[str]]:
    """Check every forced channel; return (missing, broken) channel names.

    Channels the bot cannot check (bad ID / no admin rights) are reported in
    `broken` and never block users — they are logged for the admin instead.
    """
    missing: list[dict] = []
    broken: list[str] = []
    for ch in channels:
        if not ch.get("force", True) or not ch.get("id"):
            continue
        try:
            member = await bot.get_chat_member(chat_id=ch["id"], user_id=telegram_id)
            status = getattr(member, "status", "")
            if status not in _MEMBER_STATUSES:
                missing.append(ch)
        except Exception as exc:
            logger.warning(
                "membership_check_failed user_tg=%s channel=%s error=%s detail=%s",
                telegram_id,
                ch["id"],
                type(exc).__name__,
                str(exc)[:200],
            )
            broken.append(f"{ch.get('name') or ch['id']}: {str(exc)[:120]}")
    return missing, broken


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
