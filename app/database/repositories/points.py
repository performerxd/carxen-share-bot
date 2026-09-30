from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import PointTransaction, TransactionType


class PointRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_transaction(
        self,
        user_id: int,
        amount: int,
        transaction_type: TransactionType,
        reason: str | None,
        reference_id: str | None = None,
    ) -> PointTransaction:
        tx = PointTransaction(
            user_id=user_id,
            amount=amount,
            transaction_type=transaction_type,
            reason=reason,
            reference_id=reference_id,
        )
        self.session.add(tx)
        await self.session.flush()
        return tx

    async def history_for_user(
        self, user_id: int, limit: int = 50, offset: int = 0
    ) -> list[PointTransaction]:
        stmt = (
            select(PointTransaction)
            .where(PointTransaction.user_id == user_id)
            .order_by(PointTransaction.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self.session.scalars(stmt)).all())
