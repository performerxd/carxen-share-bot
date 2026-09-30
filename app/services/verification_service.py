"""Private-channel verification logic. Membership is always checked via the Telegram API."""
import enum

from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging_config import get_logger
from app.database.models import User
from app.database.repositories.users import UserRepository
from app.services.referral_service import ReferralActivation, activate_pending_referral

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


async def check_membership(bot: Bot, telegram_id: int) -> VerificationOutcome:
    """Ask Telegram whether the user is a member of the mandatory private channel."""
    if not settings.private_channel_id:
        return VerificationOutcome(
            MembershipStatus.CANNOT_CHECK,
            "PRIVATE_CHANNEL_ID is not configured",
        )
    try:
        member = await bot.get_chat_member(chat_id=settings.private_channel_id, user_id=telegram_id)
    except Exception as exc:
        logger.warning(
            "membership_check_failed user_tg=%s channel=%s error=%s",
            telegram_id,
            settings.private_channel_id,
            type(exc).__name__,
        )
        return VerificationOutcome(MembershipStatus.CANNOT_CHECK, type(exc).__name__)
    status = getattr(member, "status", "")
    if status in _MEMBER_STATUSES:
        return VerificationOutcome(MembershipStatus.MEMBER)
    return VerificationOutcome(MembershipStatus.NOT_MEMBER, str(status))


async def verify_user(
    session: AsyncSession, bot: Bot, user: User
) -> tuple[bool, VerificationOutcome, bool]:
    """Verify the user; on success mark verified and activate any pending referral.

    Returns (verified, outcome, referral_activated).
    """
    outcome = await check_membership(bot, user.telegram_id)
    if not outcome.is_member:
        logger.info(
            "verification_denied user_tg=%s status=%s detail=%s",
            user.telegram_id,
            outcome.status.value,
            outcome.detail,
        )
        return False, outcome, False

    users = UserRepository(session)
    await users.set_verified(user)
    activation = await activate_pending_referral(session, user)
    logger.info(
        "verification_success user_tg=%s referral=%s",
        user.telegram_id,
        activation.value,
    )
    return True, outcome, activation == ReferralActivation.ACTIVATED
