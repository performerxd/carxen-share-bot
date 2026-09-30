"""Referral management."""
from fastapi import APIRouter, Request

from app.admin.auth import AdminSession
from app.admin.deps import flash_from_request, page_params, render
from app.database.models import Referral
from app.database.repositories.referrals import ReferralRepository
from app.database.repositories.users import UserRepository
from app.database.session import session_factory

router = APIRouter(prefix="/referrals")


@router.get("")
async def referrals_list(request: Request, admin_session: AdminSession):
    page, per_page, offset = page_params(request)
    async with session_factory() as session:
        referrals, total = await ReferralRepository(session).list_referrals(
            limit=per_page, offset=offset
        )
        repo = UserRepository(session)
        user_cache: dict[int, object] = {}

        async def get_user(uid: int):
            if uid not in user_cache:
                user_cache[uid] = await repo.get_by_id(uid)
            return user_cache[uid]

        rows = []
        for r in referrals:
            rows.append(
                {
                    "referral": r,
                    "referrer": await get_user(r.referrer_user_id),
                    "referred": await get_user(r.referred_user_id),
                }
            )
    total_pages = max(1, (total + per_page - 1) // per_page)
    return render(
        "referrals.html",
        request,
        admin_session,
        rows=rows,
        total=total,
        page=page,
        total_pages=total_pages,
        flash=flash_from_request(request),
    )
