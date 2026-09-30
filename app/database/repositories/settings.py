from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AppSetting


class SettingsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, key: str) -> str | None:
        row = await self.session.get(AppSetting, key)
        return row.value if row else None

    async def set(self, key: str, value: str | None) -> None:
        row = await self.session.get(AppSetting, key)
        if row is None:
            row = AppSetting(key=key, value=value)
            self.session.add(row)
        else:
            row.value = value
        await self.session.flush()

    async def all_settings(self) -> dict[str, str]:
        rows = (await self.session.scalars(select(AppSetting))).all()
        return {row.key: (row.value or "") for row in rows}
