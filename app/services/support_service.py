"""Support ticket business logic with anti-abuse rate limiting."""
import enum
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging_config import get_logger
from app.database.models import (
    SenderType,
    SupportMessage,
    SupportTicket,
    TicketStatus,
    User,
)
from app.database.repositories.support import SupportRepository

logger = get_logger(__name__)

MAX_OPEN_TICKETS_PER_USER = 3
TICKET_COOLDOWN_SECONDS = 120
MAX_MESSAGE_LENGTH = 3800


class TicketCreation(str, enum.Enum):
    CREATED = "created"
    TOO_MANY_OPEN = "too_many_open"
    COOLDOWN = "cooldown"
    EMPTY = "empty"


class SupportService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = SupportRepository(session)

    async def create_ticket(
        self,
        user: User,
        text: str | None,
        message_type: str = "text",
        telegram_file_id: str | None = None,
    ) -> tuple[TicketCreation, SupportTicket | None]:
        if not text and not telegram_file_id:
            return TicketCreation.EMPTY, None
        if text and len(text) > MAX_MESSAGE_LENGTH:
            text = text[:MAX_MESSAGE_LENGTH]

        open_count = await self.repo.open_count_for_user(user.id)
        if open_count >= MAX_OPEN_TICKETS_PER_USER:
            logger.info("ticket_rejected reason=too_many_open user_tg=%s", user.telegram_id)
            return TicketCreation.TOO_MANY_OPEN, None

        last = await self.repo.last_ticket_for_user(user.id)
        if last is not None:
            created = last.created_at
            if created is not None and datetime.now(UTC) - created < timedelta(
                seconds=TICKET_COOLDOWN_SECONDS
            ):
                logger.info("ticket_rejected reason=cooldown user_tg=%s", user.telegram_id)
                return TicketCreation.COOLDOWN, None

        ticket = await self.repo.create(user_id=user.id, subject=(text or "")[:120] or None)
        await self.repo.add_message(
            ticket_id=ticket.id,
            sender_type=SenderType.USER,
            text=text,
            message_type=message_type,
            telegram_file_id=telegram_file_id,
        )
        logger.info(
            "ticket_created ticket_id=%s user_tg=%s type=%s",
            ticket.id,
            user.telegram_id,
            message_type,
        )
        return TicketCreation.CREATED, ticket

    async def add_user_message(
        self, ticket_id: int, text: str | None, message_type: str = "text", file_id: str | None = None
    ) -> SupportMessage:
        return await self.repo.add_message(ticket_id, SenderType.USER, text, message_type, file_id)

    async def add_admin_reply(self, ticket_id: int, text: str) -> SupportMessage | None:
        ticket = await self.repo.get_by_id(ticket_id)
        if ticket is None:
            return None
        msg = await self.repo.add_message(ticket_id, SenderType.ADMIN, text)
        if ticket.status == TicketStatus.OPEN:
            await self.repo.set_status(ticket, TicketStatus.IN_PROGRESS)
        logger.info("admin_reply ticket_id=%s", ticket_id)
        return msg

    async def set_status(self, ticket_id: int, status: TicketStatus) -> SupportTicket | None:
        ticket = await self.repo.get_by_id(ticket_id)
        if ticket is None:
            return None
        await self.repo.set_status(ticket, status)
        logger.info("ticket_status ticket_id=%s status=%s", ticket_id, status.value)
        return ticket

    async def list_user_tickets(self, user_id: int) -> list[SupportTicket]:
        """All tickets for a user, newest first (small volume: fetch + sort)."""
        from sqlalchemy import select

        rows = await self.session.execute(
            select(SupportTicket)
            .where(SupportTicket.user_id == user_id)
            .order_by(SupportTicket.created_at.desc())
            .limit(5)
        )
        return list(rows.scalars().all())

    async def create_direct_chat_ticket(self, user: User) -> SupportTicket | None:
        """Ticket shell for direct admin-panel chats. Bypasses the open-ticket
        and cooldown limits (only created when no usable ticket exists)."""
        ticket = await self.repo.create(user_id=user.id, subject="Direct chat")
        logger.info(
            "direct_chat_ticket_created ticket_id=%s user_tg=%s", ticket.id, user.telegram_id
        )
        return ticket
