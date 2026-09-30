from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Referral, ReferralStatus, User


class ReferralRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_referred_user(self, referred_user_id: int) -> Referral | None:
        return await self.session.scalar(
            select(Referral).where(Referral.referred_user_id == referred_user_id)
        )

    async def create(self, referrer_user_id: int, referred_user_id: int) -> Referral:
        referral = Referral(
            referrer_user_id=referrer_user_id, referred_user_id=referred_user_id
        )
        self.session.add(referral)
        await self.session.flush()
        return referral

    async def count_all(self, status: ReferralStatus | None = None) -> int:
        stmt = select(func.count(Referral.id))
        if status is not None:
            stmt = stmt.where(Referral.status == status)
        return int(await self.session.scalar(stmt) or 0)

    async def count_for_referrer(self, referrer_user_id: int) -> int:
        return int(
            await self.session.scalar(
                select(func.count(Referral.id)).where(
                    Referral.referrer_user_id == referrer_user_id,
                    Referral.status == ReferralStatus.ACTIVE,
                )
            )
            or 0
        )

    async def list_referrals(
        self, referrer_user_id: int | None = None, limit: int = 50, offset: int = 0
    ) -> tuple[list[Referral], int]:
        stmt = select(Referral)
        count_stmt = select(func.count(Referral.id))
        if referrer_user_id is not None:
            stmt = stmt.where(Referral.referrer_user_id == referrer_user_id)
            count_stmt = count_stmt.where(Referral.referrer_user_id == referrer_user_id)
        total = await self.session.scalar(count_stmt) or 0
        stmt = stmt.order_by(Referral.created_at.desc()).limit(limit).offset(offset)
        rows = list((await self.session.scalars(stmt)).all())
        return rows, int(total)

    async def referred_users_for(self, referrer_user_id: int) -> list[User]:
        stmt = (
            select(User)
            .join(Referral, Referral.referred_user_id == User.id)
            .where(Referral.referrer_user_id == referrer_user_id)
            .order_by(Referral.created_at.desc())
            .limit(100)
        )
        return list((await self.session.scalars(stmt)).all())
