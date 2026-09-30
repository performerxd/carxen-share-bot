"""Referral business logic: safe registration of pending referrals and one-time activation."""
import enum
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging_config import get_logger
from app.database.models import ReferralStatus, TransactionType, User
from app.database.repositories.referrals import ReferralRepository
from app.database.repositories.users import UserRepository
from app.services.points_service import PointsService
from app.services.settings_service import KEY_REFERRAL_REWARD, get_setting

logger = get_logger(__name__)

START_PARAM_PREFIX = "ref_"


class ReferralRegistration(str, enum.Enum):
    CREATED = "created"
    SELF_REFERRAL = "self_referral"
    ALREADY_REFERRED = "already_referred"
    INVALID_REFERRER = "invalid_referrer"
    INVALID_PARAM = "invalid_param"


class ReferralActivation(str, enum.Enum):
    ACTIVATED = "activated"
    NO_PENDING = "no_pending"
    ERROR = "error"


def parse_start_param(parameter: str | None) -> int | None:
    """Extract a valid referrer telegram id from a /start deep-link parameter."""
    if not parameter:
        return None
    value = parameter.strip()
    if not value.startswith(START_PARAM_PREFIX):
        return None
    payload = value[len(START_PARAM_PREFIX):]
    if not payload.isdigit() or len(payload) > 15:
        return None
    telegram_id = int(payload)
    if telegram_id <= 0:
        return None
    return telegram_id


async def register_pending_referral(
    session: AsyncSession, referred_user: User, referrer_telegram_id: int
) -> ReferralRegistration:
    users = UserRepository(session)
    referrals = ReferralRepository(session)

    referrer = await users.get_by_telegram_id(referrer_telegram_id)
    if referrer is None or referrer.is_blocked:
        logger.info("referral_rejected reason=invalid_referrer referrer_tg=%s", referrer_telegram_id)
        return ReferralRegistration.INVALID_REFERRER

    if referrer.id == referred_user.id:
        logger.info("referral_rejected reason=self_referral user_tg=%s", referred_user.telegram_id)
        return ReferralRegistration.SELF_REFERRAL

    existing = await referrals.get_by_referred_user(referred_user.id)
    if existing is not None:
        logger.info("referral_rejected reason=already_referred user_tg=%s", referred_user.telegram_id)
        return ReferralRegistration.ALREADY_REFERRED

    await referrals.create(referrer_user_id=referrer.id, referred_user_id=referred_user.id)
    logger.info(
        "referral_created referrer_tg=%s referred_tg=%s",
        referrer.telegram_id,
        referred_user.telegram_id,
    )
    return ReferralRegistration.CREATED


async def activate_pending_referral(session: AsyncSession, referred_user: User) -> ReferralActivation:
    """Activate a pending referral and award points exactly once.

    Runs inside the caller's transaction: the balance update, the referral status
    flip and the point transaction commit atomically together.
    """
    referrals = ReferralRepository(session)
    referral = await referrals.get_by_referred_user(referred_user.id)
    if referral is None or referral.status != ReferralStatus.PENDING:
        return ReferralActivation.NO_PENDING

    try:
        reward_raw = await get_setting(session, KEY_REFERRAL_REWARD, "1")
        reward = max(0, int(reward_raw))
    except ValueError:
        reward = 1

    referral.status = ReferralStatus.ACTIVE
    referral.activated_at = referral.activated_at or datetime.now(UTC)
    referral.points_awarded = reward

    referred_user.referred_by_id = referral.referrer_user_id

    if reward > 0:
        points_service = PointsService(session)
        await points_service.award(
            user_id=referral.referrer_user_id,
            amount=reward,
            transaction_type=TransactionType.REFERRAL,
            reason=f"Referral of user {referred_user.telegram_id}",
            reference_id=str(referral.id),
        )

    logger.info(
        "referral_activated referral_id=%s referrer_user_id=%s referred_tg=%s reward=%d",
        referral.id,
        referral.referrer_user_id,
        referred_user.telegram_id,
        reward,
    )
    return ReferralActivation.ACTIVATED
