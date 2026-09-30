"""Point transaction ledger (audit of all balance changes)."""
from fastapi import APIRouter, Request
from sqlalchemy import func, select

from app.admin.auth import AdminSession
from app.admin.deps import flash_from_request, page_params, render
from app.database.models import PointTransaction, User
from app.database.session import session_factory

router = APIRouter(prefix="/transactions")


@router.get("")
async def transactions_list(request: Request, admin_session: AdminSession):
    page, per_page, offset = page_params(request)
    async with session_factory() as session:
        count_stmt = select(func.count(PointTransaction.id))
        stmt = (
            select(PointTransaction, User)
            .join(User, User.id == PointTransaction.user_id)
            .order_by(PointTransaction.id.desc())
            .limit(per_page)
            .offset(offset)
        )
        total = await session.scalar(count_stmt) or 0
        rows = list((await session.execute(stmt)).all())
    total_pages = max(1, (int(total) + per_page - 1) // per_page)
    return render(
        "transactions.html",
        request,
        admin_session,
        rows=rows,
        total=int(total),
        page=page,
        total_pages=total_pages,
        flash=flash_from_request(request),
    )
