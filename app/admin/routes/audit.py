"""Audit log viewer."""
from fastapi import APIRouter, Request

from app.admin.auth import AdminSession
from app.admin.deps import flash_from_request, page_params, render
from app.database.repositories.audit import AuditRepository
from app.database.session import session_factory

router = APIRouter(prefix="/audit")


@router.get("")
async def audit_list(request: Request, admin_session: AdminSession):
    page, per_page, offset = page_params(request)
    async with session_factory() as session:
        logs, total = await AuditRepository(session).list_logs(limit=per_page, offset=offset)
    total_pages = max(1, (total + per_page - 1) // per_page)
    return render(
        "audit.html",
        request,
        admin_session,
        logs=logs,
        total=total,
        page=page,
        total_pages=total_pages,
        flash=flash_from_request(request),
    )
