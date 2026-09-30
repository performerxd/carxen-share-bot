from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Content, MenuItem


class ContentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, content_id: int) -> Content | None:
        return await self.session.get(Content, content_id)

    async def create(self, **kwargs) -> Content:
        content = Content(**kwargs)
        self.session.add(content)
        await self.session.flush()
        return content

    async def delete(self, content: Content) -> None:
        await self.session.delete(content)
        await self.session.flush()

    async def list_all(self, limit: int = 100, offset: int = 0) -> tuple[list[Content], int]:
        total = await self.session.scalar(select(func.count(Content.id))) or 0
        stmt = select(Content).order_by(Content.sort_order, Content.id).limit(limit).offset(offset)
        rows = list((await self.session.scalars(stmt)).all())
        return rows, int(total)

    async def count_active(self, locked_only: bool | None = None) -> int:
        stmt = select(func.count(Content.id)).where(Content.is_active.is_(True))
        if locked_only is True:
            stmt = stmt.where(Content.required_points > 0)
        elif locked_only is False:
            stmt = stmt.where(Content.required_points == 0)
        return int(await self.session.scalar(stmt) or 0)


class MenuRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, item_id: int) -> MenuItem | None:
        return await self.session.get(MenuItem, item_id)

    async def create(self, **kwargs) -> MenuItem:
        item = MenuItem(**kwargs)
        self.session.add(item)
        await self.session.flush()
        return item

    async def delete(self, item: MenuItem) -> None:
        await self.session.delete(item)
        await self.session.flush()

    async def top_level_active(self) -> list[MenuItem]:
        stmt = (
            select(MenuItem)
            .where(MenuItem.parent_id.is_(None), MenuItem.is_active.is_(True))
            .order_by(MenuItem.sort_order, MenuItem.id)
        )
        return list((await self.session.scalars(stmt)).all())

    async def children_active(self, parent_id: int) -> list[MenuItem]:
        stmt = (
            select(MenuItem)
            .where(MenuItem.parent_id == parent_id, MenuItem.is_active.is_(True))
            .order_by(MenuItem.sort_order, MenuItem.id)
        )
        return list((await self.session.scalars(stmt)).all())

    async def list_all(self, limit: int = 200, offset: int = 0) -> tuple[list[MenuItem], int]:
        total = await self.session.scalar(select(func.count(MenuItem.id))) or 0
        stmt = select(MenuItem).order_by(MenuItem.sort_order, MenuItem.id).limit(limit).offset(offset)
        rows = list((await self.session.scalars(stmt)).all())
        return rows, int(total)
