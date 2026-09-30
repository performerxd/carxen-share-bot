from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AuditLog


class AuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def log(
        self,
        action: str,
        admin_id: str | None = None,
        admin_username: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        details: str | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            admin_id=admin_id,
            admin_username=admin_username,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def list_logs(self, limit: int = 100, offset: int = 0) -> tuple[list[AuditLog], int]:
        total = await self.session.scalar(select(func.count(AuditLog.id))) or 0
        stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit).offset(offset)
        rows = list((await self.session.scalars(stmt)).all())
        return rows, int(total)
