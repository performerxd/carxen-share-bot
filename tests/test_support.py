"""Support ticket tests: creation, rate limits, statuses, replies."""
from app.database.repositories.support import SupportRepository
from app.database.models import SenderType, TicketStatus
from app.database.repositories.users import UserRepository
from app.services.support_service import SupportService, TicketCreation


async def make_user(session, telegram_id: int):
    return await UserRepository(session).create(
        telegram_id=telegram_id, username=None, first_name="S", last_name=None, language_code=None
    )


async def test_ticket_created_with_unique_id_and_message(session):
    user = await make_user(session, 6001)
    service = SupportService(session)

    result, ticket = await service.create_ticket(user, "My bot is broken")
    assert result == TicketCreation.CREATED
    assert ticket is not None and ticket.id > 0
    assert ticket.status == TicketStatus.OPEN
    ticket_id = ticket.id

    session.expire_all()
    stored = await SupportRepository(session).get_by_id(ticket_id)
    assert stored is not None
    assert len(stored.messages) == 1
    assert stored.messages[0].sender_type == SenderType.USER
    assert stored.messages[0].text == "My bot is broken"


async def test_empty_ticket_rejected(session):
    user = await make_user(session, 6002)
    result, ticket = await SupportService(session).create_ticket(user, None)
    assert result == TicketCreation.EMPTY and ticket is None


async def test_cooldown_blocks_immediate_second_ticket(session):
    user = await make_user(session, 6003)
    service = SupportService(session)
    result1, _ = await service.create_ticket(user, "first")
    assert result1 == TicketCreation.CREATED
    result2, _ = await service.create_ticket(user, "second")
    assert result2 == TicketCreation.COOLDOWN


async def test_open_ticket_limit(session):
    user = await make_user(session, 6004)
    service = SupportService(session)
    import asyncio

    results = []
    for i in range(4):
        result, _ = await service.create_ticket(user, f"msg {i}")
        results.append(result)
        # bypass cooldown for the test by simulating time passing
        last = await SupportRepository(session).last_ticket_for_user(user.id)
        from datetime import UTC, datetime, timedelta

        last.created_at = datetime.now(UTC) - timedelta(seconds=999)
        await session.flush()
    assert results.count(TicketCreation.CREATED) == 3
    assert results[-1] == TicketCreation.TOO_MANY_OPEN


async def test_admin_reply_and_status_flow(session):
    user = await make_user(session, 6005)
    service = SupportService(session)
    _, ticket = await service.create_ticket(user, "help please")

    msg = await service.add_admin_reply(ticket.id, "We are on it!")
    assert msg.sender_type == SenderType.ADMIN
    stored = await SupportRepository(session).get_by_id(ticket.id)
    assert stored.status == TicketStatus.IN_PROGRESS

    await service.set_status(ticket.id, TicketStatus.WAITING)
    stored = await SupportRepository(session).get_by_id(ticket.id)
    assert stored.status == TicketStatus.WAITING

    await service.set_status(ticket.id, TicketStatus.CLOSED)
    stored = await SupportRepository(session).get_by_id(ticket.id)
    assert stored.status == TicketStatus.CLOSED
    assert stored.closed_at is not None


async def test_reopen_clears_closed_at(session):
    user = await make_user(session, 6006)
    service = SupportService(session)
    _, ticket = await service.create_ticket(user, "reopen me")
    await service.set_status(ticket.id, TicketStatus.CLOSED)
    await service.set_status(ticket.id, TicketStatus.OPEN)
    stored = await SupportRepository(session).get_by_id(ticket.id)
    assert stored.status == TicketStatus.OPEN
    assert stored.closed_at is None
