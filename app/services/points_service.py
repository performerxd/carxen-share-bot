"""Point balance changes — every change creates an auditable transaction."""
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging_config import get_logger
from app.database.models import TransactionType
from app.database.repositories.points import PointRepository
from app.database.repositories.users import UserRepository

logger = get_logger(__name__)


@dataclass
class PointAdjustmentResult:
    ok: bool
    new_balance: int = 0
    reason: str = ""


class PointsService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.points = PointRepository(session)

    async def award(
        self,
        user_id: int,
        amount: int,
        transaction_type: TransactionType,
        reason: str | None,
        reference_id: str | None = None,
    ) -> int:
        """Apply a signed amount to the balance and record a transaction."""
        if amount == 0:
            raise ValueError("Point amount must not be zero")
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise ValueError(f"User {user_id} does not exist")
        user.points += amount
        await self.points.create_transaction(
            user_id=user_id,
            amount=amount,
            transaction_type=transaction_type,
            reason=reason,
            reference_id=reference_id,
        )
        logger.info(
            "point_transaction user_id=%s amount=%+d type=%s reference=%s",
            user.telegram_id,
            amount,
            transaction_type.value,
            reference_id,
        )
        return user.points

    async def admin_adjust(
        self,
        user_id: int,
        amount: int,
        reason: str,
        admin_label: str,
        audit_log=None,
    ) -> PointAdjustmentResult:
        """Manual admin adjustment, optionally writing an audit entry via callback."""
        if amount == 0:
            return PointAdjustmentResult(False, 0, "Amount must not be zero")
        user = await self.users.get_by_id(user_id)
        if user is None:
            return PointAdjustmentResult(False, 0, "User not found")
        new_balance = await self.award(
            user_id=user_id,
            amount=amount,
            transaction_type=TransactionType.ADMIN_ADJUSTMENT,
            reason=reason,
        )
        if audit_log is not None:
            await audit_log(
                action="points_adjust",
                target_type="user",
                target_id=str(user.telegram_id),
                details=f"Admin {admin_label} adjusted points by {amount:+d}. Reason: {reason}",
            )
        return PointAdjustmentResult(True, new_balance)
