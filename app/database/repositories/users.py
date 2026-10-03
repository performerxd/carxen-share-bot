from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import User


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        return await self.session.scalar(select(User).where(User.telegram_id == telegram_id))

    async def get_by_id(self, user_id: int) -> User | None:
        return await self.session.get(User, user_id)

    async def create(
        self,
        telegram_id: int,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        language_code: str | None,
    ) -> User:
        user = User(
            telegram_id=telegram_id,
            username=username,
            first_name=first_name,
            last_name=last_name,
            language_code=language_code,
            last_activity_at=datetime.now(UTC),
        )
        self.session.add(user)
        await self.session.flush()
        return user

    async def update_from_telegram(
        self,
        user: User,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        language_code: str | None,
    ) -> User:
        user.username = username
        user.first_name = first_name
        user.last_name = last_name
        user.language_code = language_code
        user.last_activity_at = datetime.now(UTC)
        await self.session.flush()
        return user

    async def set_verified(self, user: User) -> None:
        user.is_verified = True
        await self.session.flush()

    async def set_verified_flag(self, user: User, verified: bool) -> None:
        user.is_verified = verified
        await self.session.flush()

    async def delete(self, user: User) -> None:
        """Delete a user; referrals/transactions/tickets cascade at DB level."""
        await self.session.delete(user)
        await self.session.flush()

    async def set_blocked(self, user: User, blocked: bool) -> None:
        user.is_blocked = blocked
        await self.session.flush()

    async def search(
        self,
        query: str | None = None,
        verified: bool | None = None,
        blocked: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[User], int]:
        stmt = select(User)
        count_stmt = select(func.count(User.id))
        if query:
            pattern = f"%{query.lstrip('@').strip()}%"
            cond = (
                User.username.ilike(pattern)
                | User.first_name.ilike(pattern)
                | User.last_name.ilike(pattern)
            )
            if query.strip().isdigit() or query.strip().lstrip("-").isdigit():
                cond = cond | (User.telegram_id == int(query.strip()))
            stmt = stmt.where(cond)
            count_stmt = count_stmt.where(cond)
        if verified is not None:
            stmt = stmt.where(User.is_verified == verified)
            count_stmt = count_stmt.where(User.is_verified == verified)
        if blocked is not None:
            stmt = stmt.where(User.is_blocked == blocked)
            count_stmt = count_stmt.where(User.is_blocked == blocked)
        total = await self.session.scalar(count_stmt) or 0
        stmt = stmt.order_by(User.created_at.desc()).limit(limit).offset(offset)
        rows = list((await self.session.scalars(stmt)).all())
        return rows, int(total)

    async def count_all(self) -> int:
        return int(await self.session.scalar(select(func.count(User.id))) or 0)

    async def count_verified(self) -> int:
        return int(
            await self.session.scalar(select(func.count(User.id)).where(User.is_verified)) or 0
        )

    async def count_joined_since(self, since: datetime) -> int:
        return int(
            await self.session.scalar(
                select(func.count(User.id)).where(User.created_at >= since)
            )
            or 0
        )

    async def audience_ids(
        self, verified_only: bool = False, min_points: int = 0
    ) -> list[int]:
        stmt = select(User.telegram_id).where(User.is_blocked.is_(False))
        if verified_only:
            stmt = stmt.where(User.is_verified.is_(True))
        if min_points > 0:
            stmt = stmt.where(User.points >= min_points)
        return list((await self.session.scalars(stmt)).all())

    @staticmethod
    def start_of_today() -> datetime:
        now = datetime.now(UTC)
        return now.replace(hour=0, minute=0, second=0, microsecond=0)

    @staticmethod
    def start_of_week() -> datetime:
        now = datetime.now(UTC)
        start = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return start
