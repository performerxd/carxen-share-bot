from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import SenderType, SupportMessage, SupportTicket, TicketStatus


class SupportRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, ticket_id: int) -> SupportTicket | None:
        return await self.session.get(SupportTicket, ticket_id)

    async def create(self, user_id: int, subject: str | None = None) -> SupportTicket:
        ticket = SupportTicket(user_id=user_id, subject=subject)
        self.session.add(ticket)
        await self.session.flush()
        return ticket

    async def add_message(
        self,
        ticket_id: int,
        sender_type: SenderType,
        text: str | None,
        message_type: str = "text",
        telegram_file_id: str | None = None,
    ) -> SupportMessage:
        msg = SupportMessage(
            ticket_id=ticket_id,
            sender_type=sender_type,
            message_type=message_type,
            text=text,
            telegram_file_id=telegram_file_id,
        )
        self.session.add(msg)
        await self.session.flush()
        return msg

    async def set_status(self, ticket: SupportTicket, status: TicketStatus) -> None:
        from app.database.base import utcnow

        ticket.status = status
        if status == TicketStatus.CLOSED:
            ticket.closed_at = utcnow()
        elif ticket.closed_at is not None:
            ticket.closed_at = None
        await self.session.flush()

    async def count_by_status(self, status: TicketStatus | None = None) -> int:
        stmt = select(func.count(SupportTicket.id))
        if status is not None:
            stmt = stmt.where(SupportTicket.status == status)
        return int(await self.session.scalar(stmt) or 0)

    async def open_count_for_user(self, user_id: int) -> int:
        return int(
            await self.session.scalar(
                select(func.count(SupportTicket.id)).where(
                    SupportTicket.user_id == user_id,
                    SupportTicket.status != TicketStatus.CLOSED,
                )
            )
            or 0
        )

    async def last_ticket_for_user(self, user_id: int) -> SupportTicket | None:
        return await self.session.scalar(
            select(SupportTicket)
            .where(SupportTicket.user_id == user_id)
            .order_by(SupportTicket.created_at.desc())
            .limit(1)
        )

    async def search(
        self,
        status: TicketStatus | None = None,
        query: str | None = None,
        user_id: int | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SupportTicket], int]:
        from app.database.models import User

        stmt = select(SupportTicket)
        count_stmt = select(func.count(SupportTicket.id))
        if status is not None:
            stmt = stmt.where(SupportTicket.status == status)
            count_stmt = count_stmt.where(SupportTicket.status == status)
        if user_id is not None:
            stmt = stmt.where(SupportTicket.user_id == user_id)
            count_stmt = count_stmt.where(SupportTicket.user_id == user_id)
        if query:
            if query.strip().isdigit():
                if int(query) >= 10**9:  # looks like a telegram id
                    stmt = stmt.join(User, User.id == SupportTicket.user_id).where(
                        User.telegram_id == int(query)
                    )
                    count_stmt = count_stmt.join(User, User.id == SupportTicket.user_id).where(
                        User.telegram_id == int(query)
                    )
                else:  # ticket number
                    stmt = stmt.where(SupportTicket.id == int(query))
                    count_stmt = count_stmt.where(SupportTicket.id == int(query))
        total = await self.session.scalar(count_stmt) or 0
        stmt = stmt.order_by(SupportTicket.created_at.desc()).limit(limit).offset(offset)
        rows = list((await self.session.scalars(stmt)).all())
        return rows, int(total)
