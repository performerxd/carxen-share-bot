"""Admin routes assembly."""
from fastapi import APIRouter

from app.admin.auth import router as auth_router
from app.admin.routes.dashboard import router as dashboard_router
from app.admin.routes.users import router as users_router
from app.admin.routes.referrals import router as referrals_router
from app.admin.routes.content import router as content_router
from app.admin.routes.menus import router as menus_router
from app.admin.routes.support import router as support_router
from app.admin.routes.broadcasts import router as broadcasts_router
from app.admin.routes.transactions import router as transactions_router
from app.admin.routes.settings import router as settings_router
from app.admin.routes.channels import router as channels_router
from app.admin.routes.audit import router as audit_router
from app.admin.routes.system import router as system_router

api_router = APIRouter()
api_router.include_router(auth_router)  # already prefixed with /admin
for section_router in (
    dashboard_router,
    users_router,
    referrals_router,
    content_router,
    menus_router,
    support_router,
    broadcasts_router,
    transactions_router,
    settings_router,
    channels_router,
    audit_router,
    system_router,
):
    api_router.include_router(section_router, prefix="/admin")
