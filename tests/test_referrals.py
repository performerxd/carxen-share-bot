"""Referral system tests: registration safety and one-time activation."""
from app.database.models import ReferralStatus, TransactionType
from app.database.repositories.points import PointRepository
from app.database.repositories.referrals import ReferralRepository
from app.database.repositories.users import UserRepository
from app.services.points_service import PointsService
from app.services.referral_service import (
    ReferralActivation,
    ReferralRegistration,
    activate_pending_referral,
    parse_start_param,
    register_pending_referral,
)


async def make_user(session, telegram_id: int):
    return await UserRepository(session).create(
        telegram_id=telegram_id, username=f"u{telegram_id}", first_name="User",
        last_name=None, language_code="en",
    )


def test_parse_start_param():
    assert parse_start_param("ref_123456789") == 123456789
    assert parse_start_param("ref_abc") is None
    assert parse_start_param("ref_-5") is None
    assert parse_start_param("anything") is None
    assert parse_start_param(None) is None
    assert parse_start_param("ref_" + "9" * 20) is None


async def test_valid_referral_registers_pending(session):
    referrer = await make_user(session, 111)
    referred = await make_user(session, 222)

    result = await register_pending_referral(session, referred, referrer.telegram_id)
    assert result == ReferralRegistration.CREATED

    referral = await ReferralRepository(session).get_by_referred_user(referred.id)
    assert referral is not None
    assert referral.status == ReferralStatus.PENDING
    assert referral.referrer_user_id == referrer.id


async def test_self_referral_rejected(session):
    user = await make_user(session, 333)
    result = await register_pending_referral(session, user, user.telegram_id)
    assert result == ReferralRegistration.SELF_REFERRAL
    assert await ReferralRepository(session).get_by_referred_user(user.id) is None


async def test_duplicate_referral_rejected(session):
    referrer1 = await make_user(session, 441)
    referrer2 = await make_user(session, 442)
    referred = await make_user(session, 443)

    assert await register_pending_referral(session, referred, referrer1.telegram_id) == ReferralRegistration.CREATED
    assert await register_pending_referral(session, referred, referrer2.telegram_id) == ReferralRegistration.ALREADY_REFERRED

    referral = await ReferralRepository(session).get_by_referred_user(referred.id)
    assert referral.referrer_user_id == referrer1.id


async def test_invalid_referrer_rejected(session):
    referred = await make_user(session, 555)
    result = await register_pending_referral(session, referred, 999999)
    assert result == ReferralRegistration.INVALID_REFERRER


async def test_activation_awards_points_exactly_once(session):
    referrer = await make_user(session, 661)
    referred = await make_user(session, 662)
    await register_pending_referral(session, referred, referrer.telegram_id)

    result = await activate_pending_referral(session, referred)
    assert result == ReferralActivation.ACTIVATED
    assert referrer.points == 1

    # Second activation attempt must be a no-op
    result2 = await activate_pending_referral(session, referred)
    assert result2 == ReferralActivation.NO_PENDING
    assert referrer.points == 1

    # Exactly one REFERRAL transaction exists
    history = await PointRepository(session).history_for_user(referrer.id)
    referral_txs = [tx for tx in history if tx.transaction_type == TransactionType.REFERRAL]
    assert len(referral_txs) == 1
    assert referral_txs[0].amount == 1

    # Balance is consistent with transaction history
    balance = sum(tx.amount for tx in history)
    assert balance == referrer.points


async def test_activation_updates_referred_by(session):
    referrer = await make_user(session, 771)
    referred = await make_user(session, 772)
    await register_pending_referral(session, referred, referrer.telegram_id)
    await activate_pending_referral(session, referred)
    assert referred.referred_by_id == referrer.id


async def test_admin_points_adjust_creates_transaction(session):
    user = await make_user(session, 881)
    service = PointsService(session)

    result = await service.admin_adjust(user.id, 10, "Promotional reward", "admin")
    assert result.ok and result.new_balance == 10

    result = await service.admin_adjust(user.id, -3, "Manual correction", "admin")
    assert result.ok and result.new_balance == 7

    history = await PointRepository(session).history_for_user(user.id)
    assert len(history) == 2
    assert sum(tx.amount for tx in history) == user.points == 7
    assert all(tx.transaction_type == TransactionType.ADMIN_ADJUSTMENT for tx in history)
