import os

# Must run before any app import: point the admin smoke tests at SQLite and
# provide local admin credentials.
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test_admin.db")
os.environ.setdefault("ADMIN_USERNAME", "admin")
os.environ.setdefault("ADMIN_PASSWORD", "test-password")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("LOGIN_ALERTS_ENABLED", "false")

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database.base import Base
import app.database.models  # noqa: F401  (register all models on the metadata)
from app.services import settings_service


@pytest_asyncio.fixture
async def engine():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session(engine):
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    settings_service.invalidate_cache()


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    settings_service.invalidate_cache()
    yield
    settings_service.invalidate_cache()
