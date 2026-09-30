"""Admin action audit logging."""
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging_config import get_logger
from app.database.repositories.audit import AuditRepository

logger = get_logger(__name__)


class AuditService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = AuditRepository(session)

    async def log(
        self,
        action: str,
        admin_id: str | None = None,
        admin_username: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        details: str | None = None,
    ) -> None:
        await self.repo.log(
            action=action,
            admin_id=admin_id,
            admin_username=admin_username,
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
        logger.info(
            "admin_action action=%s admin=%s target=%s/%s",
            action,
            admin_id or admin_username,
            target_type,
            target_id,
        )
