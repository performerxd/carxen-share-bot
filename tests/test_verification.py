"""Verification service tests with a mocked Telegram bot."""
import pytest

from app.core.config import settings
from app.database.repositories.referrals import ReferralRepository
from app.database.repositories.users import UserRepository
from app.services.referral_service import register_pending_referral
from app.services.verification_service import MembershipStatus, verify_user


class FakeMember:
    def __init__(self, status: str) -> None:
        self.status = status


class FakeBot:
    def __init__(self, status: str | None = "member", error: Exception | None = None) -> None:
        self._status = status
        self._error = error
        self.calls: list[int] = []

    async def get_chat_member(self, chat_id: int, user_id: int) -> FakeMember:
        self.calls.append(user_id)
        if self._error is not None:
            raise self._error
        return FakeMember(self._status)


@pytest.fixture(autouse=True)
def private_channel(monkeypatch):
    monkeypatch.setattr(settings, "private_channel_id", -1001234567890)


async def make_pair(session, referrer_tg: int, referred_tg: int):
    users = UserRepository(session)
    referrer = await users.create(telegram_id=referrer_tg, username=None, first_name="R", last_name=None, language_code=None)
    referred = await users.create(telegram_id=referred_tg, username=None, first_name="F", last_name=None, language_code=None)
    await register_pending_referral(session, referred, referrer_tg)
    return referrer, referred


async def test_member_verified_and_referral_activated(session):
    referrer, referred = await make_pair(session, 1001, 1002)
    bot = FakeBot(status="member")

    verified, outcome, activated = await verify_user(session, bot, referred)
    assert verified is True
    assert outcome.status == MembershipStatus.MEMBER
    assert activated is True
    assert referred.is_verified is True
    assert referrer.points == 1


async def test_non_member_denied(session):
    _, referred = await make_pair(session, 2001, 2002)
    bot = FakeBot(status="left")

    verified, outcome, activated = await verify_user(session, bot, referred)
    assert verified is False
    assert outcome.status == MembershipStatus.NOT_MEMBER
    assert referred.is_verified is False
    # No pending referral was activated
    referral = await ReferralRepository(session).get_by_referred_user(referred.id)
    assert referral.status == "pending"


async def test_administrator_and_creator_count_as_member(session):
    users = UserRepository(session)
    u1 = await users.create(telegram_id=3001, username=None, first_name="A", last_name=None, language_code=None)
    u2 = await users.create(telegram_id=3002, username=None, first_name="B", last_name=None, language_code=None)

    verified1, _, _ = await verify_user(session, FakeBot("administrator"), u1)
    verified2, _, _ = await verify_user(session, FakeBot("creator"), u2)
    assert verified1 and verified2


async def test_telegram_error_is_not_treated_as_member(session):
    users = UserRepository(session)
    user = await users.create(telegram_id=4001, username=None, first_name="C", last_name=None, language_code=None)
    bot = FakeBot(error=RuntimeError("Bad Request: user not found"))

    verified, outcome, _ = await verify_user(session, bot, user)
    assert verified is False
    assert outcome.status == MembershipStatus.CANNOT_CHECK
    assert user.is_verified is False


async def test_pressing_verify_alone_does_not_verify(session):
    """Simulates a user who clicks Verify without ever joining: API says 'left'."""
    users = UserRepository(session)
    user = await users.create(telegram_id=5001, username=None, first_name="D", last_name=None, language_code=None)
    bot = FakeBot(status="kicked")

    verified, _, _ = await verify_user(session, bot, user)
    assert verified is False
    assert user.is_verified is False
