from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Broadcast


class BroadcastRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, broadcast_id: int) -> Broadcast | None:
        return await self.session.get(Broadcast, broadcast_id)

    async def create(self, **kwargs) -> Broadcast:
        broadcast = Broadcast(**kwargs)
        self.session.add(broadcast)
        await self.session.flush()
        return broadcast

    async def list_all(self, limit: int = 50, offset: int = 0) -> tuple[list[Broadcast], int]:
        total = await self.session.scalar(select(func.count(Broadcast.id))) or 0
        stmt = select(Broadcast).order_by(Broadcast.created_at.desc()).limit(limit).offset(offset)
        rows = list((await self.session.scalars(stmt)).all())
        return rows, int(total)

    async def totals(self) -> dict[str, int]:
        rows = (await self.session.scalars(select(Broadcast))).all()
        return {
            "sent": sum(b.sent for b in rows),
            "delivered": sum(b.delivered for b in rows),
            "failed": sum(b.failed for b in rows),
            "blocked": sum(b.blocked for b in rows),
        }
