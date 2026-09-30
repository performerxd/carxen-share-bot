"""Dashboard with key statistics."""
from fastapi import APIRouter, Request
from sqlalchemy import func, select

from app.admin.auth import AdminSession
from app.admin.deps import flash_from_request, render
from app.database.models import Content, MenuItem, PointTransaction, User
from app.database.repositories.referrals import ReferralRepository
from app.database.repositories.support import SupportRepository
from app.database.repositories.users import UserRepository
from app.database.session import session_factory

router = APIRouter()


@router.get("", name="dashboard")
async def dashboard(request: Request, admin_session: AdminSession):
    async with session_factory() as session:
        users = UserRepository(session)
        total_users = await users.count_all()
        verified_users = await users.count_verified()
        joined_today = await users.count_joined_since(UserRepository.start_of_today())
        joined_week = await users.count_joined_since(UserRepository.start_of_week())
        total_referrals = await ReferralRepository(session).count_all()
        points_issued = await session.scalar(
            select(func.coalesce(func.sum(PointTransaction.amount), 0)).where(
                PointTransaction.amount > 0
            )
        )
        open_tickets = await SupportRepository(session).count_by_status()
        active_content = await session.scalar(
            select(func.count(Content.id)).where(Content.is_active.is_(True))
        )
        locked_content = await session.scalar(
            select(func.count(Content.id)).where(
                Content.is_active.is_(True), Content.required_points > 0
            )
        )
        active_menus = await session.scalar(
            select(func.count(MenuItem.id)).where(MenuItem.is_active.is_(True))
        )
    stats = {
        "total_users": total_users,
        "verified_users": verified_users,
        "joined_today": joined_today,
        "joined_week": joined_week,
        "total_referrals": total_referrals,
        "points_issued": int(points_issued or 0),
        "open_tickets": open_tickets,
        "active_content": int(active_content or 0),
        "locked_content": int(locked_content or 0),
        "active_menus": int(active_menus or 0),
    }
    return render("dashboard.html", request, admin_session, stats=stats, flash=flash_from_request(request))
