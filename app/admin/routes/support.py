"""Support ticket management."""
from fastapi import APIRouter, Request

from app.admin.auth import AdminSession, check_csrf
from app.admin.deps import audit, flash_from_request, page_params, redirect_with_flash, render
from app.database.models import TicketStatus
from app.database.repositories.support import SupportRepository
from app.database.repositories.users import UserRepository
from app.database.session import session_factory
from app.services.support_service import SupportService
from app.services.telegram_gateway import TelegramGateway

router = APIRouter(prefix="/tickets")

STATUSES = [s.value for s in TicketStatus]


def _parse_status(value: str | None) -> TicketStatus | None:
    if not value:
        return None
    try:
        return TicketStatus(value)
    except ValueError:
        return None


@router.get("")
async def tickets_list(request: Request, admin_session: AdminSession):
    page, per_page, offset = page_params(request)
    status = _parse_status(request.query_params.get("status"))
    query = request.query_params.get("q") or None
    async with session_factory() as session:
        tickets, total = await SupportRepository(session).search(
            status=status, query=query, limit=per_page, offset=offset
        )
        repo = UserRepository(session)
        rows = []
        for t in tickets:
            rows.append({"ticket": t, "user": await repo.get_by_id(t.user_id)})
    total_pages = max(1, (total + per_page - 1) // per_page)
    return render(
        "tickets.html",
        request,
        admin_session,
        rows=rows,
        total=total,
        page=page,
        total_pages=total_pages,
        statuses=STATUSES,
        status=status.value if status else "",
        query=query or "",
        flash=flash_from_request(request),
    )


@router.get("/{ticket_id}")
async def ticket_detail(ticket_id: int, request: Request, admin_session: AdminSession):
    async with session_factory() as session:
        repo = SupportRepository(session)
        ticket = await repo.get_by_id(ticket_id)
        if ticket is None:
            return redirect_with_flash("/tickets", "Ticket not found.", "error")
        user = await UserRepository(session).get_by_id(ticket.user_id)
    return render(
        "ticket_detail.html",
        request,
        admin_session,
        ticket=ticket,
        user=user,
        statuses=STATUSES,
        flash=flash_from_request(request),
    )


@router.post("/{ticket_id}/reply")
async def ticket_reply(ticket_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    reply = str(form.get("reply", "")).strip()
    if not reply:
        return redirect_with_flash(f"/tickets/{ticket_id}", "Reply is empty.", "error")
    async with session_factory() as session:
        service = SupportService(session)
        ticket = await service.repo.get_by_id(ticket_id)
        if ticket is None:
            return redirect_with_flash("/tickets", "Ticket not found.", "error")
        user = await UserRepository(session).get_by_id(ticket.user_id)
        await service.add_admin_reply(ticket_id, reply)
        await session.commit()
    if user is not None:
        gateway = TelegramGateway()
        ok, status = await gateway.send_message(
            user.telegram_id,
            f"💬 <b>Support reply (ticket #{ticket_id})</b>\n\n{reply}",
        )
        note = "Reply delivered to the user." if ok else "Reply saved, but delivery to the user failed."
        await audit("ticket_reply", admin_session, target_type="ticket", target_id=str(ticket_id))
        return redirect_with_flash(f"/tickets/{ticket_id}", note, "success" if ok else "error")
    return redirect_with_flash(f"/tickets/{ticket_id}", "Reply saved.")


@router.post("/{ticket_id}/status")
async def ticket_status(ticket_id: int, request: Request, admin_session: AdminSession):
    await check_csrf(request, admin_session)
    form = await request.form()
    status = _parse_status(str(form.get("status", "")))
    if status is None:
        return redirect_with_flash(f"/tickets/{ticket_id}", "Invalid status.", "error")
    async with session_factory() as session:
        service = SupportService(session)
        ticket = await service.set_status(ticket_id, status)
        await session.commit()
    if ticket is None:
        return redirect_with_flash("/tickets", "Ticket not found.", "error")
    await audit("ticket_status", admin_session, target_type="ticket", target_id=str(ticket_id), details=status.value)
    return redirect_with_flash(f"/tickets/{ticket_id}", f"Status changed to {status.value}.")
